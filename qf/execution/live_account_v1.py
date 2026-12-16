"""LIVE account source for the existing native supervisor and account gate."""
from base64 import b64decode
from datetime import datetime,timezone,timedelta
from decimal import Decimal
from http.client import HTTPException
import copy
import fcntl
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import secrets
import sqlite3
import stat
import threading
from contextlib import closing
from time import monotonic
from types import ModuleType, SimpleNamespace

from executor.account_gate_v1 import AccountGate,EXTERNAL_FLOW_TYPES,FLOW_LATE_MS,FLOW_SETTLE_MS,LiveTargetAccountFeeUnavailable,LiveTargetOpenRiskUnavailable,POLICY,digest,encoded,stamp
from executor.position_policy import policy_for,is_dynamic
from executor.account_native_client import RULE_SOURCE_BYTES,read_fixed,read_fixed_bytes,atomic_bytes
from executor.account_native_root import NativeAccountRoot,native_target_trade_identity,ordinary_slot
from executor.execution_environment import entry_deadline,environment
from executor.live_venue_v1 import BinanceReads,ReadError,number,pair,reconcile
from producer.contract_v1 import ContractError,canonical,sha256,strict_json,utc

# #1331: identity of this Root process. An offer is priced again after expiry only if this same
# process created it, so no publisher without the attempt ledger (an older build after a version
# switch, or another process) can have shown it to the Worker without leaving an attempt row.
_NET_OFFER_PUBLISHER = secrets.token_hex(16)
_NET_ORDER_PUBLICATION_TABLES = (
    'CREATE TABLE IF NOT EXISTS live_rule_net_order_publish_attempts (attempt INTEGER PRIMARY KEY AUTOINCREMENT, '
    'scope TEXT NOT NULL, client_id TEXT NOT NULL, order_sha256 TEXT NOT NULL, recorded_at TEXT NOT NULL)',
    'CREATE TABLE IF NOT EXISTS live_rule_net_order_publish_refusals (attempt INTEGER PRIMARY KEY, '
    'scope TEXT NOT NULL, client_id TEXT NOT NULL, reason TEXT NOT NULL, recorded_at TEXT NOT NULL)')


LIVE_SOURCE_BYTES = 4_000_000
LOG = logging.getLogger(__name__)


FLOW_WINDOW_MS=7*24*3600*1000
FLOW_MAX_PAGES=20

def asset_clock(account):
    """The USDT wallet's last-change time (ms) in a /fapi/v3/account response, or None.

    A transfer dated after it is not in that balance yet, whatever the read
    time. Missing or malformed: None, and the gate falls back to read time.
    """
    if type(account) is not dict or type(account.get('assets')) is not list:return None
    rows=[a for a in account['assets'] if type(a) is dict and a.get('asset')=='USDT']
    t=rows[0].get('updateTime') if len(rows)==1 else None
    return t if type(t) is int and t>0 else None


def save_source(path,value):
    from executor.native_test_rotation import atomic
    raw=encoded(value).encode()
    if len(raw)>LIVE_SOURCE_BYTES:raise ReadError('live_source_capacity')
    atomic(path,raw)


def retain_entry_observation(directory, latest_sha, plan, *, eligible, cutoff):
    """Keep a bounded alias of each eligible publication until a request can bind it."""
    window = directory / '.entry-source-window'
    if not eligible and not os.path.lexists(window):
        return
    window.mkdir(mode=0o700, exist_ok=True)
    info = window.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
        raise ReadError('live_entry_source_window')
    if eligible:
        # LATEST is replaced atomically. The alias keeps these same bytes after
        # later polls or a fresh account adapter; it never changes LATEST.
        alias = window / (latest_sha + '.json')
        try:
            os.link(directory / 'LATEST.json', alias, follow_symlinks=False)
        except FileExistsError:
            pass
    source_sha = plan.get('source_sha256') if type(plan) is dict else None
    # A committed request has priority over unused captures within the budget.
    # Trim first so a failed original write cannot accumulate window entries.
    aliases = []
    for path in window.iterdir():
        if re.fullmatch(r'[0-9a-f]{64}\.json', path.name):
            info = path.lstat()
            if stat.S_ISREG(info.st_mode) and info.st_uid == os.geteuid():
                aliases.append((path.stem == source_sha, info.st_mtime_ns, info.st_size, path))
    remaining = LIVE_SOURCE_BYTES
    for _, mtime, size, path in sorted(aliases, reverse=True):
        if mtime < cutoff * 1_000_000_000 or size > remaining:
            path.unlink()
        else:
            remaining -= size
    if isinstance(source_sha, str) and re.fullmatch('[0-9a-f]{64}', source_sha):
        old = window / (source_sha + '.json')
        original = directory / old.name
        if old.is_file() and not old.is_symlink() and not os.path.lexists(original):
            info = old.stat()
            if info.st_mtime >= cutoff and 0 < info.st_size <= LIVE_SOURCE_BYTES:
                raw = old.read_bytes()
                stamp_matches = json.loads(raw)['venue']['observed_at'] == plan.get('observed_at')
                if hashlib.sha256(raw).hexdigest() == source_sha and stamp_matches:
                    atomic_bytes(original, raw, maximum=LIVE_SOURCE_BYTES)


def commission_policy(value):
    """Explicit observation acceptance policy, not a venue rate guarantee.

    Coverage is a frozen Mini research-pool superset, not a trading whitelist.
    There is deliberately no implicit age derived from orders, models or gates.
    """
    keys={'producer_id','account_scope','reader_source_commit','max_age_seconds','coverage'}
    if (type(value)is not dict or set(value)!=keys
            or type(value['producer_id'])is not str or not re.fullmatch('[A-Za-z0-9][A-Za-z0-9._-]{0,79}',value['producer_id'])
            or type(value['account_scope'])is not list or len(value['account_scope'])!=3
            or value['account_scope'][:2]!=['LIVE','binance']
            or not all(type(x)is str and x for x in value['account_scope'])
            or type(value['reader_source_commit'])is not str or not re.fullmatch('[0-9a-f]{40}',value['reader_source_commit'])
            or type(value['max_age_seconds'])is not int or value['max_age_seconds']<=0):
        raise ReadError('commission_source_policy')
    timedelta(seconds=value['max_age_seconds'])
    coverage=value['coverage']
    if (type(coverage)is not dict or set(coverage)!={'pairs','source_refs'}
            or type(coverage['pairs'])is not list or not coverage['pairs']
            or len(coverage['pairs'])!=len(set(coverage['pairs']))
            or any(type(x)is not str or not re.fullmatch('[A-Z0-9]+/USDT:USDT',x)for x in coverage['pairs'])
            or type(coverage['source_refs'])is not list or not coverage['source_refs']):
        raise ReadError('commission_source_coverage')
    for ref in coverage['source_refs']:
        if (set(ref)!={'path','bytes','sha256'}or type(ref['path'])is not str or not ref['path']
                or type(ref['bytes'])is not int or ref['bytes']<=0
                or not re.fullmatch('[0-9a-f]{64}',str(ref['sha256']))):
            raise ReadError('commission_source_coverage')
    if len(encoded(value).encode())>50_000:raise ReadError('commission_source_policy_bound')
    return copy.deepcopy(value)


class CommissionProvider:
    """Optional GET-only work in the existing Parent, independent of child DBs.

    One in-flight reader never waits on the Parent's order/exit observation.
    The same capture is usable by readonly bootstrap; only publish writes the
    active carrier. Current and previous cache bytes are bounded, while used
    originals remain in Mini's durable HTTP/frozen inputs and existing backup.
    """
    def __init__(self,directory,policy,*,reader_factory=BinanceReads,clock=None,current_policy=None,
                 candidate=False,paper_incumbent=False):
        if type(candidate) is not bool:raise ReadError('commission_source_candidate_flag')
        if type(paper_incumbent) is not bool or (candidate and paper_incumbent):
            raise ReadError('commission_source_paper_incumbent_flag')
        self.directory=Path(directory)/'live_sources';self.policy=commission_policy(policy)
        self.reader_factory=reader_factory;self.clock=clock or(lambda:datetime.now(timezone.utc))
        self.current_policy=current_policy;self.thread=None
        prefix='COMMISSION'
        if candidate:prefix+='_CANDIDATE'
        if paper_incumbent:prefix+='_PAPER_INCUMBENT'
        current=prefix if candidate or paper_incumbent else prefix+'_CURRENT'
        self.current_name=current+'.json'
        self.previous_name=prefix+'_PREVIOUS.json'
        self.state_name=prefix+'_STATE.json'
        self.lock_name=current+'.lock'

    def _raw(self,name):
        path=self.directory/name
        if not path.exists():return None
        return read_fixed_bytes(path,os.geteuid(),limit=50_000)

    def _context(self,record):
        cfg=record['account_gate_scope']
        if (record.get('mode')!='LIVE' or cfg.get('environment')!='LIVE'
                or [cfg.get('environment'),cfg.get('exchange'),cfg.get('account_id')]!=self.policy['account_scope']):
            raise ReadError('commission_source_account_scope')
        return cfg,digest([self.policy,cfg['credentials_file'],cfg['credentials_identity']])

    def capture(self,record,*,stop=None):
        """GET/validate only: no cache, DB, gate, permit, signing or order write."""
        cfg,context=self._context(record);before=self._raw(self.current_name)
        reader=self.reader_factory(cfg['credentials_file'],credential_identity=cfg['credentials_identity'])
        sources=[];obtained=[];errors={}
        for name in self.policy['coverage']['pairs']:
            if stop is not None and stop.is_set():raise ReadError('commission_source_stopped')
            try:
                row=reader.commission(name.split('/')[0]+'USDT')
                if row['pair']!=name:raise ReadError('commission_source_pair')
                sources.extend(row['sources']);obtained.append(name)
                if len(encoded(sources).encode())>50_000:raise ReadError('commission_source_capacity')
            except ReadError as error:
                if str(error)=='commission_source_capacity':raise
                errors[name]=str(error)if re.fullmatch('[a-z0-9_]+',str(error))else type(error).__name__
            finally:
                reader.sources.clear()  # Keep one HTTP response plus the bounded successful set.
        if not sources:raise ReadError('commission_source_no_current_rates')
        from producer.contract_v1 import utc
        observed=[utc(x['received_at'])for x in sources];now=self.clock()
        end=min(observed)+timedelta(seconds=self.policy['max_age_seconds'])
        if max(observed)>now or end<=now:raise ReadError('commission_source_observation_time')
        packet={'schema_version':1,'producer_id':self.policy['producer_id'],
            'account_scope':self.policy['account_scope'],'reader_source_commit':self.policy['reader_source_commit'],
            'valid_until':stamp(end),'original_sources':sources}
        raw=encoded(packet).encode()
        if len(raw)>50_000:raise ReadError('commission_source_capacity')
        return {'packet':packet,'raw':raw,'context_sha256':context,'before_sha256':hashlib.sha256(before).hexdigest()if before is not None else None,
                'obtained_pairs':obtained,'errors':errors,'observed_at':stamp(min(observed))}

    def publish(self,captured,*,stop=None):
        """Serialize only this cache; never take or upgrade a financial lock."""
        if stop is not None and stop.is_set():return 'STOPPED'
        packet=captured['packet']
        if (packet.get('producer_id')!=self.policy['producer_id']
                or packet.get('account_scope')!=self.policy['account_scope']
                or packet.get('reader_source_commit')!=self.policy['reader_source_commit']
                or encoded(packet).encode()!=captured['raw']):
            raise ReadError('commission_source_capture_binding')
        self.directory.mkdir(parents=True,exist_ok=True,mode=0o700)
        fd=os.open(self.directory/self.lock_name,os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW|os.O_CLOEXEC,0o600)
        try:
            try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:return 'WAIT_CURRENT_SOURCE_WRITER'
            if self.current_policy is not None:
                current=self.current_policy()
                if current is None or commission_policy(current)!=self.policy:
                    return 'WAIT_PROVIDER_CONFIGURATION_CHANGED'
            before=self._raw(self.current_name)
            if (hashlib.sha256(before).hexdigest()if before is not None else None)!=captured['before_sha256']:
                return 'WAIT_CURRENT_SOURCE_CHANGED'
            if stop is not None and stop.is_set():return 'STOPPED'
            if before is not None:atomic_bytes(self.directory/self.previous_name,before,maximum=50_000)
            atomic_bytes(self.directory/self.current_name,captured['raw'],maximum=50_000)
            prior={}
            try:prior=read_fixed(self.directory/self.state_name,os.geteuid(),limit=50_000)
            except (OSError,ValueError):pass
            failures=min(prior.get('failures',0)+1,6)if captured['errors']else 0
            state={'state':'RECEIVED','context_sha256':captured['context_sha256'],
                'sha256':hashlib.sha256(captured['raw']).hexdigest(),'observed_at':captured['observed_at'],
                'valid_until':captured['packet']['valid_until'],'obtained_pairs':captured['obtained_pairs'],
                'missing_pairs':sorted(captured['errors']),'failures':failures,
                'next_attempt_at':stamp(self.clock()+timedelta(seconds=min(300,5*2**failures)if failures else 0))}
            atomic_bytes(self.directory/self.state_name,encoded(state).encode(),maximum=50_000)
            return 'RECEIVED'
        finally:os.close(fd)

    def _run(self,record,stop,context):
        try:self.publish(self.capture(record,stop=stop),stop=stop)
        except Exception as error:
            if stop.is_set():return
            try:
                self.directory.mkdir(parents=True,exist_ok=True,mode=0o700)
                prior=read_fixed(self.directory/self.state_name,os.geteuid(),limit=50_000)if (self.directory/self.state_name).exists()else{}
                failures=min(prior.get('failures',0)+1,6)
                state={**prior,'state':'UNKNOWN_RETAIN_ORIGINAL',
                    'context_sha256':context,'failures':failures,'error':type(error).__name__,
                    'next_attempt_at':stamp(self.clock()+timedelta(seconds=min(300,5*2**failures)))}
                atomic_bytes(self.directory/self.state_name,encoded(state).encode(),maximum=50_000)
            except Exception:pass  # Optional failure reporting cannot touch the financial gate.

    def tick(self,record,stop):
        if stop.is_set():return 'STOPPED'
        if self.thread is not None and self.thread.is_alive():return 'READ_IN_FLIGHT'
        if self.current_policy is not None:
            latest=self.current_policy()
            if latest is None:return 'DISABLED'
            latest=commission_policy(latest)
            if latest['reader_source_commit']!=self.policy['reader_source_commit']:return 'WAIT_READER_RELEASE'
            self.policy=latest
        _,context=self._context(record)
        from producer.contract_v1 import utc
        now=self.clock();state={}
        try:state=read_fixed(self.directory/self.state_name,os.geteuid(),limit=50_000)
        except (OSError,ValueError):pass
        if state.get('context_sha256')==context:
            if state.get('next_attempt_at')and now<utc(state['next_attempt_at']):return 'BACKOFF'
            raw=self._raw(self.current_name)
            if state.get('state')=='RECEIVED'and raw is not None and hashlib.sha256(raw).hexdigest()==state.get('sha256'):
                due=utc(state['observed_at'])+timedelta(seconds=self.policy['max_age_seconds']/2)
                if now<due and not state.get('missing_pairs'):return 'CURRENT'
        self.thread=threading.Thread(target=self._run,args=(copy.deepcopy(record),stop,context),
            name='qf-current-commission-read',daemon=True)
        self.thread.start();return 'READ_STARTED'


def paper_incumbent_commission_provider(directory, release_root, descriptor, *, primary_policy, current_descriptor):
    """Load the explicitly pinned historical venue reader for the paper carrier."""
    if (type(descriptor)is not dict or set(descriptor)!={'policy','venue_sha256'}
            or not re.fullmatch('[0-9a-f]{64}',str(descriptor['venue_sha256']))):
        raise ReadError('paper_incumbent_commission_reader_pin')
    paper=commission_policy(descriptor['policy'])
    primary=commission_policy(primary_policy)
    if (paper['producer_id']!=primary['producer_id'] or paper['account_scope']!=primary['account_scope']
            or paper['reader_source_commit']==primary['reader_source_commit']
            or not set(paper['coverage']['pairs'])<=set(primary['coverage']['pairs'])):
        raise ReadError('paper_incumbent_commission_reader_scope')
    path=Path(release_root)/'executor/paper_incumbent_commission_venue.py'
    raw=read_fixed_bytes(path,os.geteuid(),limit=128_000)
    if sha256(raw)!=descriptor['venue_sha256']:
        raise ReadError('paper_incumbent_commission_reader_pin')
    module=ModuleType('_qf_paper_incumbent_commission_venue')
    module.__file__=str(path)
    exec(compile(raw,str(path),'exec'),module.__dict__)
    if (not callable(getattr(module,'BinanceReads',None))
            or not isinstance(getattr(module,'ReadError',None),type)
            or not issubclass(module.ReadError,Exception)):
        raise ReadError('paper_incumbent_commission_reader_interface')
    frozen=copy.deepcopy(descriptor)

    def reader_factory(path,*,credential_identity):
        reader=module.BinanceReads(path,credential_identity=credential_identity)

        def commission(symbol):
            try:
                return reader.commission(symbol)
            except module.ReadError as error:
                raise ReadError(str(error)) from error

        return SimpleNamespace(commission=commission,sources=reader.sources)

    def active_policy():
        return paper if current_descriptor()==frozen else None

    return CommissionProvider(directory,paper,reader_factory=reader_factory,
                              current_policy=active_policy,paper_incumbent=True)


def _distinct_fill_ids(fills):
    if type(fills) is not list:
        return False
    ids = [fill.get('id') for fill in fills if type(fill) is dict]
    return (len(ids) == len(fills)
            and all(type(fill_id) is int and fill_id >= 0 for fill_id in ids)
            and len(set(ids)) == len(ids))


class LiveAccountRoot(NativeAccountRoot):
    def __init__(self,consumer,record,*,worker_uid=65532,clock=None,reader_factory=BinanceReads,
                 manage_only=False):
        if environment(record)!='LIVE':raise ReadError('live_account_scope')
        self.consumer,self.record=consumer,record;self.cfg=record['account_gate_scope']
        self.uid=worker_uid;self.owner=Path(consumer.db).stat().st_uid
        self.base=Path(consumer.directory)/record['package_sha256']
        self.clock=clock or(lambda:datetime.now(timezone.utc));self.incident=None;self.retired_history=None
        self.entry_mode=self.cfg.get('entry_mode','STRATEGY')
        self.gate=AccountGate(consumer.db,environment='LIVE',exchange=self.cfg['exchange'],
            account_id=self.cfg['account_id'],policy=policy_for(self.cfg),clock=self.clock,
            commission_quote_check=self._commission_quote_check,live_target_order_check=self._target_order_check)
        self.reader_factory=reader_factory;self.venue_orders={};self.venue=None;self.no_order_proofs=[]
        self.venue_source_sha256 = None
        self._target_fee = None
        self._entry_attribution_candidates = []
        self.manage_only = manage_only
        with consumer.connect()as c:
            c.execute('CREATE TABLE IF NOT EXISTS live_venue_orders_v1(pair TEXT,order_id TEXT,body TEXT NOT NULL,PRIMARY KEY(pair,order_id))')
            c.execute('CREATE TABLE IF NOT EXISTS live_funding_v1(run_id TEXT,trade_id INTEGER,body TEXT NOT NULL,PRIMARY KEY(run_id,trade_id))')

    def stage_rule_revision(self, package_digests, *, expected_previous, validation_method=None):
        """Pin verified rule inputs in the original account book before publishing them.

        Rule data can advance without replacing the running writer or any of its
        pending orders. Promotion to a Worker control is a separate operation.
        """
        if (type(package_digests) not in (list, tuple)
                or any(type(item) is not str or not re.fullmatch(r'[0-9a-f]{64}', item)
                       for item in package_digests)
                or len(set(package_digests)) != len(package_digests)):
            raise ContractError('live_rule_package_set')
        writer = self.consumer._authoritative(self.record)
        with self.gate.tx() as connection:
            return self._stage_rule_revision(connection, writer, package_digests, expected_previous, validation_method)

    def _stage_rule_revision(self, connection, writer, package_digests, expected_previous, validation_method=None):
        from executor.live_net_targets import EQUAL_VALIDATION_ENVELOPE, VALIDATION_ENVELOPE_METHODS, validation_weights

        row = connection.execute('SELECT status,record FROM runs WHERE digest=?',
                                 (writer['package_sha256'],)).fetchone()
        if row is None or row[0] != 'RUNNING' or json.loads(row[1]) != writer:
            raise ContractError('live_rule_original_writer_changed')
        ordinary_slot(self.consumer, writer, connection)
        connection.execute('''CREATE TABLE IF NOT EXISTS live_rule_revisions (
            scope TEXT NOT NULL, revision INTEGER NOT NULL, revision_sha256 TEXT NOT NULL,
            body TEXT NOT NULL, PRIMARY KEY(scope,revision))''')
        prior = connection.execute('''SELECT revision,revision_sha256,body FROM live_rule_revisions
            WHERE scope=? ORDER BY revision DESC LIMIT 1''', (self.gate.scope,)).fetchone()
        previous = json.loads(prior[2]) if prior else None
        if prior and (type(previous) is not dict or prior[0] != previous.get('revision')
                      or prior[2] != encoded(previous) or prior[1] != digest(previous)):
            raise ContractError('live_rule_revision_binding_changed')
        if validation_method is None:
            validation_method = (previous or {}).get('validation_weights', {}).get('method', EQUAL_VALIDATION_ENVELOPE)
        if validation_method not in VALIDATION_ENVELOPE_METHODS:
            raise ContractError('live_net_validation_weights_changed')
        now = self.clock()
        carried = self._expired_rule_members(connection,writer,now)
        members = [self._rule_member(connection,item,writer,now)
                   for item in sorted(set(package_digests)-carried.keys())]
        members.extend(carried.values())
        members.sort(key=lambda item:item[0]['package_sha256'])
        sources = [source for source, _ in members]
        now = self.clock()
        if any(now >= utc(source['expires_at']) and source.get('exit_only_carry') is not True
               for source in sources):
            raise ContractError('live_rule_member_expired')
        payload = {'schema_version': 1, 'writer_run_id': writer['run_id'],
                   'writer_package_sha256': writer['package_sha256'], 'rules': sources,
                   'validation_weights': {'method': validation_method,
                                          'shares': validation_weights(sources)}}
        if prior:
            if all(previous.get(key) == value for key, value in payload.items()):
                self._stage_rule_sources(members)
                self._stage_rule_input_file('rule-revisions', prior[1] + '.json', prior[2].encode(), LIVE_SOURCE_BYTES)
                return {'revision_sha256': prior[1], **previous}
        prior_pin = prior[1] if prior else None
        if expected_previous != prior_pin:
            raise ContractError('live_rule_previous_revision_changed')
        if prior and now < utc(previous['staged_at']):
            raise ContractError('live_rule_revision_clock_regressed')
        body = dict(payload, revision=prior[0] + 1 if prior else 1,
                    previous_revision_sha256=prior_pin, staged_at=stamp(now))
        text = encoded(body)
        raw = text.encode()
        if len(raw) > LIVE_SOURCE_BYTES:
            raise ContractError('live_rule_revision_capacity')
        pin = sha256(raw)
        self._stage_rule_sources(members)
        self._stage_rule_input_file('rule-revisions', pin + '.json', raw, LIVE_SOURCE_BYTES)
        connection.execute('INSERT INTO live_rule_revisions VALUES (?,?,?,?)',
                           (self.gate.scope, body['revision'], pin, text))
        return {'revision_sha256': pin, **body}

    def previously_published_rules(self):
        with self.consumer.connect() as connection:
            if not connection.execute("SELECT 1 FROM sqlite_schema WHERE name='live_rule_publications'").fetchone():
                return set()
            return self._previously_published_rules(connection)

    def _previously_published_rules(self, connection):
        rows = connection.execute("""SELECT DISTINCT json_extract(member.value,'$.package_sha256')
            FROM live_rule_publications p JOIN live_rule_revisions r USING(scope,revision,revision_sha256)
            JOIN json_each(r.body,'$.rules') AS member WHERE p.scope=? AND p.run_id=?""",
            (self.gate.scope,self.record['run_id']))
        return {row[0] for row in rows}

    def replenish_rule_inputs(self, control, packages, *, report_waiting=False):
        """Publish admitted rules without adding a second vote for unchanged inputs."""
        from executor.account_native_client import check_entry_control, net_activation_enabled

        writer = self.consumer._authoritative(self.record)
        gate = self.base/'control/entry_gate.json'
        now = self.clock()
        check_entry_control(writer,control,now=now)
        offer = control.get('live_target_order')
        if (control.get('live_rule_execution') != 'SIGNED_NET_TARGET_V1'
                or control['reconciliation'] != 'PASS' or control.get('capacity_blocker')
                or any(control.get(key) for key in ('live_retirement','live_retirement_hold','live_retirement_error'))
                or (offer is not None and now < utc(offer['valid_until']))
                or not net_activation_enabled(gate,self.owner,writer) or not self.enabled()):
            return None
        with self.gate.tx() as connection:
            prior = connection.execute('''SELECT p.revision_sha256,r.body FROM live_rule_publications p
                JOIN live_rule_revisions r USING(scope,revision,revision_sha256)
                WHERE p.scope=? AND p.run_id=? ORDER BY p.revision DESC LIMIT 1''',
                (self.gate.scope,writer['run_id'])).fetchone()
            latest = connection.execute('''SELECT revision_sha256 FROM live_rule_revisions
                WHERE scope=? ORDER BY revision DESC LIMIT 1''',(self.gate.scope,)).fetchone()
            if not prior or (prior[0],) != latest or prior[0] != control.get('live_rule_revision_sha256'):
                return None
            original = json.loads(prior[1])
            if (prior != (digest(original),encoded(original)) or original['writer_run_id'] != writer['run_id']
                    or original['writer_package_sha256'] != writer['package_sha256']):
                raise ContractError('live_rule_published_revision_changed')
            active = [rule for rule in original['rules'] if now < utc(rule['expires_at'])]
            existing = {rule['package_sha256'] for rule in active}

            def entry_identity(rule):
                return (rule['strategy_class'], rule['strategy_sha256'],
                        rule['params_sha256'], rule['config_fragment_sha256'])

            # Keep the incumbent through its entry lifetime. Exit-only carry does
            # not vote, so an identical successor can join after that lifetime.
            identities = {entry_identity(rule) for rule in active if rule.get('exit_only_carry') is not True}
            added = []
            waiting = []
            for package in sorted(set(packages) - self._previously_published_rules(connection)):
                try:
                    source, _ = self._rule_member(connection,package,writer,now)
                except (OSError, ValueError, KeyError, TypeError):
                    continue
                if source.get('minimum_validation_authority') is None:
                    continue
                identity = entry_identity(source)
                if identity in identities:
                    waiting.append(package)
                    continue
                identities.add(identity)
                added.append(package)
            if not added:
                if report_waiting and waiting:
                    return {'waiting_same_rule': waiting}
                return None
            revision = self._stage_rule_revision(connection,writer,existing.union(added),prior[0])
            check_entry_control(writer,control,now=self.clock())
            if read_fixed(gate,self.owner,50_000) != control:
                raise ContractError('live_rule_replenishment_gate_changed')
            self._publish_rule_inputs(connection,control,revision)
            return {'revision':revision['revision'],'revision_sha256':revision['revision_sha256'],'added':added}

    def _expired_rule_members(self, connection, writer, now):
        """Carry previously published expired rules only while their recorded contribution needs an exit."""
        tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
        if not {'live_rule_publications','live_rule_net_targets'} <= tables:
            return {}
        key = (self.gate.scope,writer['run_id'])
        targets = connection.execute('''SELECT targets_sha256,body FROM live_rule_net_targets
            WHERE scope=? AND run_id=? ORDER BY revision DESC,boundary DESC LIMIT 1''',key).fetchone()
        if not targets:
            return {}
        recorded = json.loads(targets[1])
        payload = {key:value for key,value in recorded.items() if key!='targets_sha256'}
        if (targets != (recorded['targets_sha256'],encoded(recorded)) or digest(payload) != targets[0]
                or recorded['run_id'] != writer['run_id'] or recorded['writer_package_sha256'] != writer['package_sha256']):
            raise ContractError('live_net_previous_target_changed')
        row = connection.execute('''SELECT p.revision_sha256,r.body FROM live_rule_publications p
            JOIN live_rule_revisions r USING(scope,revision,revision_sha256)
            WHERE p.scope=? AND p.run_id=? ORDER BY p.revision DESC LIMIT 1''',key).fetchone()
        if row is None:
            raise ContractError('live_rule_published_revision_changed')
        revision = json.loads(row[1])
        if (row != (digest(revision),encoded(revision)) or revision['writer_run_id']!=writer['run_id']
                or revision['writer_package_sha256']!=writer['package_sha256']):
            raise ContractError('live_rule_published_revision_changed')
        retained = {}
        for source in revision['rules']:
            package = source['package_sha256']
            if utc(source['expires_at']) > now or not recorded['contributions'].get(package):
                continue
            blobs = {}
            for name in ('strategy_sha256','params_sha256','config_fragment_sha256'):
                pin = source[name]
                if not re.fullmatch(r'[0-9a-f]{64}',pin):
                    raise ContractError('live_rule_original_source_changed')
                blob = read_fixed_bytes(self.base/'control'/'rule-sources'/(pin+'.blob'),self.owner,RULE_SOURCE_BYTES)
                if sha256(blob) != pin:
                    raise ContractError('live_rule_original_source_changed')
                blobs[pin] = blob
            retained[package] = dict(source,exit_only_carry=True), blobs
        return retained

    def _rule_member(self, connection, package, writer, now):
        from executor.live_first_entry_v1 import EVALUATED_MINIMUM, RENEWAL
        from executor.live_timed_exit import signed_duration_hours
        from executor.position_policy import MINIMUM_ENTRY_SIZING

        if package == writer['package_sha256']:
            (prepared_at,) = connection.execute('SELECT prepared_at FROM runs WHERE digest=?', (package,)).fetchone()
            record = writer
            manifest, files = self.consumer._verified_package(package, utc(prepared_at))
            if not self.consumer.live_entry_authorized(record, now):
                raise ContractError('live_rule_original_entry_closed')
            proof = record.get('live_entry_admission')
        else:
            record, manifest, files, proof = self.consumer._verified_live_selection(
                connection, package, now=now, predecessor=writer['package_sha256'])
        scope = record['account_gate_scope']
        # A different prepared Worker profile can authorize rule data only for
        # the same account, engine and financial policy as the running writer.
        scope_keys = ('environment', 'exchange', 'account_id', 'credentials_file',
                      'credentials_identity', 'live_switch_file', 'source_commit')
        if (any(scope[key] != self.cfg[key] for key in scope_keys)
                or policy_for(scope) != self.gate.policy
                or record['execution_profile']['engine'] != writer['execution_profile']['engine']):
            raise ContractError('live_rule_account_or_engine_changed')
        fragment = strict_json(files['config_fragment.json'])
        fixed = read_fixed(self.base/'input/config.json',self.owner,50_000)
        if fragment['timeframe'] != fixed['timeframe'] or not set(fragment['pairs']) <= set(writer['pairs']):
            raise ContractError('live_rule_market_scope_unavailable')
        strategy_pin, params_pin = sha256(files['strategy.py']), sha256(files['params.json'])
        if (record['producer_id'] != manifest['producer_id']
                or record['strategy_class'] != manifest['strategy_class']
                or record['expires_at'] != manifest['expires_at']
                or record['pairs'] != fragment['pairs']
                or record['strategy_sha256'] != strategy_pin or record['params_sha256'] != params_pin
                or not utc(manifest['generated_at']) <= now < entry_deadline(record)):
            raise ContractError('live_rule_signed_member_binding')
        config_pin = sha256(files['config_fragment.json'])
        source = {'package_sha256': package, 'prepared_sha256': digest(record),
                'admission_sha256': None if proof is None else sha256(canonical(proof)),
                'strategy_class': manifest['strategy_class'], 'strategy_sha256': strategy_pin,
                'params_sha256': params_pin, 'config_fragment_sha256': config_pin,
                'params_mode': record['params_mode'], 'timeframe': fragment['timeframe'], 'pairs': fragment['pairs'],
                'source_at': manifest['generated_at'], 'expires_at': stamp(entry_deadline(record))}
        if proof and scope.get('entry_sizing') == MINIMUM_ENTRY_SIZING and proof['kind'] in (*EVALUATED_MINIMUM, RENEWAL):
            source['minimum_validation_authority'] = proof['kind']
        if (source['params_mode'] == 'SOURCE_FROZEN_METADATA'
                or (source['params_mode'] == 'DEFAULTS' and strict_json(files['params.json']) == {})):
            hours = signed_duration_hours(files['strategy.py'], source['strategy_class'])
            if hours is not None:
                source['holding_duration_hours'] = hours
        return source, {strategy_pin: files['strategy.py'], params_pin: files['params.json'],
                        config_pin: files['config_fragment.json']}

    def _stage_rule_sources(self, members):
        sources = {pin: data for _, files in members for pin, data in files.items()}
        for pin, data in sources.items():
            self._stage_rule_input_file('rule-sources', pin + '.blob', data, RULE_SOURCE_BYTES)

    def _stage_rule_input_file(self, subdirectory, filename, raw, maximum):
        parent = self.base / 'control'
        info = parent.lstat()
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid != self.owner or info.st_mode & 0o022
                or parent.resolve() != parent):
            raise ContractError('live_rule_publication_directory')
        directory = parent / subdirectory
        try:
            directory.mkdir(mode=0o755)
        except FileExistsError:
            pass
        else:
            fd = os.open(parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        info = directory.lstat()
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid != self.owner or info.st_mode & 0o022
                or directory.resolve() != directory):
            raise ContractError('live_rule_publication_directory')
        path = directory / filename
        try:
            previous = read_fixed_bytes(path, self.owner, maximum)
        except FileNotFoundError:
            atomic_bytes(path, raw, mode=0o644, maximum=maximum)
            previous = read_fixed_bytes(path, self.owner, maximum)
        if raw != previous:
            raise ContractError('live_rule_publication_content_changed')

    def publish_rule_inputs(self, control, revision):
        """Record an explicit publication for this writer in the original account book."""
        pin = revision['revision_sha256']
        if (control['run_id'] != self.record['run_id'] or control['package_sha256'] != self.record['package_sha256']
                or revision['writer_run_id'] != control['run_id']
                or revision['writer_package_sha256'] != control['package_sha256']
                or type(pin) is not str or not re.fullmatch(r'[0-9a-f]{64}', pin)):
            raise ContractError('live_rule_publication_writer_changed')
        with self.gate.tx() as connection:
            return self._publish_rule_inputs(connection,control,revision)

    def _publish_rule_inputs(self, connection, control, revision):
        pin = revision['revision_sha256']
        live = connection.execute('SELECT run_id,status FROM runs WHERE digest=?',
                                  (control['package_sha256'],)).fetchone()
        if live != (control['run_id'], 'RUNNING'):
            raise ContractError('live_rule_publication_writer_changed')
        latest = connection.execute('''SELECT revision_sha256,body FROM live_rule_revisions
            WHERE scope=? ORDER BY revision DESC LIMIT 1''', (self.gate.scope,)).fetchone()
        body = {key: value for key, value in revision.items() if key != 'revision_sha256'}
        if latest != (pin, encoded(body)) or digest(body) != pin:
            raise ContractError('live_rule_publication_revision_changed')
        self._stage_rule_input_file('rule-revisions', pin + '.json', latest[1].encode(), LIVE_SOURCE_BYTES)
        connection.execute('''CREATE TABLE IF NOT EXISTS live_rule_publications (
            scope TEXT NOT NULL, run_id TEXT NOT NULL, revision INTEGER NOT NULL,
            revision_sha256 TEXT NOT NULL, published_at TEXT NOT NULL,
            PRIMARY KEY(scope, run_id, revision))''')
        previous = connection.execute('''SELECT revision,revision_sha256
            FROM live_rule_publications WHERE scope=? AND run_id=? ORDER BY revision DESC LIMIT 1''',
            (self.gate.scope, control['run_id'])).fetchone()
        if previous != (body['revision'], pin):
            if previous is not None and previous[0] >= body['revision']:
                raise ContractError('live_rule_publication_regressed')
            connection.execute('INSERT INTO live_rule_publications VALUES (?,?,?,?,?)',
                               (self.gate.scope, control['run_id'], body['revision'], pin, stamp(self.clock())))
        return dict(control, live_rule_revision_sha256=pin)

    def published_rule_control(self, control):
        """Project the published revision into each fresh gate, including after restart."""
        if (control['run_id'] != self.record['run_id']
                or control['package_sha256'] != self.record['package_sha256']):
            raise ContractError('live_rule_publication_writer_changed')
        with self.consumer.connect() as connection:
            connection.execute('BEGIN')
            table = connection.execute("SELECT 1 FROM sqlite_schema "
                                       "WHERE type='table' AND name='live_rule_publications'").fetchone()
            if table is None:
                return control
            row = connection.execute('''SELECT p.revision,p.revision_sha256,r.revision_sha256,r.body
                FROM live_rule_publications p LEFT JOIN live_rule_revisions r
                  ON r.scope=p.scope AND r.revision=p.revision
                WHERE p.scope=? AND p.run_id=? ORDER BY p.revision DESC LIMIT 1''',
                (self.gate.scope, control['run_id'])).fetchone()
            targets = None
            if connection.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name='live_rule_net_targets'").fetchone():
                found = connection.execute('''SELECT targets_sha256,body FROM live_rule_net_targets
                    WHERE scope=? AND run_id=? ORDER BY revision DESC,boundary DESC LIMIT 1''',
                    (self.gate.scope, control['run_id'])).fetchone()
                if found:
                    targets = json.loads(found[1])
                    payload = {key:value for key,value in targets.items() if key != 'targets_sha256'}
                    if found != (targets['targets_sha256'], encoded(targets)) or digest(payload) != found[0]:
                        raise ContractError('live_net_previous_target_changed')
        if row is None:
            return control
        number, pin, staged_pin, text = row
        if (pin != staged_pin or type(pin) is not str or not re.fullmatch(r'[0-9a-f]{64}', pin)
                or type(text) is not str):
            raise ContractError('live_rule_published_revision_changed')
        raw = text.encode()
        if len(raw) > LIVE_SOURCE_BYTES:
            raise ContractError('live_rule_published_revision_changed')
        body = json.loads(text)
        if (type(body) is not dict or body.get('revision') != number
                or body.get('writer_run_id') != control['run_id']
                or body.get('writer_package_sha256') != control['package_sha256']
                or encoded(body) != text or sha256(raw) != pin):
            raise ContractError('live_rule_published_revision_changed')
        path = self.base / 'control' / 'rule-revisions' / (pin + '.json')
        if read_fixed_bytes(path, self.owner, LIVE_SOURCE_BYTES) != raw:
            raise ContractError('live_rule_published_file_changed')
        projected = dict(control, live_rule_revision_sha256=pin)
        projected.pop('live_rule_exit_only_packages', None)
        projected.pop('live_rule_entry_until', None)
        now = self.clock()
        if control.get('live_rule_execution') == 'SIGNED_NET_TARGET_V1':
            active_deadlines = [utc(rule['expires_at']) for rule in body['rules']
                                if rule.get('exit_only_carry') is not True
                                and utc(rule['source_at']) <= now < utc(rule['expires_at'])]
            if active_deadlines:
                projected['live_rule_entry_until'] = stamp(min(active_deadlines))
        if targets:
            accepted = targets['contributions']
            continuing = set()
            if (targets['revision_sha256'] == pin and targets.get('exit_only_valid_until')
                    and now < utc(targets['exit_only_valid_until'])):
                continuing = set(targets['exit_only_packages'])
            eligible = [rule['package_sha256'] for rule in body['rules'] if utc(rule['expires_at']) <= now
                        and (accepted.get(rule['package_sha256']) or rule['package_sha256'] in continuing)]
            if eligible:
                projected['live_rule_exit_only_packages'] = sorted(eligible)
        return projected

    def _expiry_projections(self, connection, targets, snapshot, target_trade_ids, unknown, *, retain):
        from executor.live_net_targets import project_rule_expiry

        if not targets.get('expiry_inputs'):
            return None
        connection.execute('''CREATE TABLE IF NOT EXISTS live_rule_expiry_projections (
            scope TEXT NOT NULL, run_id TEXT NOT NULL, pair TEXT NOT NULL, revision INTEGER NOT NULL,
            boundary TEXT NOT NULL, body TEXT NOT NULL, body_sha256 TEXT NOT NULL,
            PRIMARY KEY(scope,run_id,pair,revision,boundary))''')
        current, preceding = {}, {}
        records = connection.execute('''SELECT pair,revision,boundary,body,body_sha256 FROM (
            SELECT pair,revision,boundary,body,body_sha256,ROW_NUMBER() OVER (
                PARTITION BY pair ORDER BY revision DESC,boundary DESC) AS recent
            FROM live_rule_expiry_projections WHERE scope=? AND run_id=? AND revision<=? AND boundary<=?
            ) WHERE recent=1''', (self.gate.scope, targets['run_id'], targets['revision'], targets['boundary']))
        for symbol, revision, boundary, raw, pin in records:
            body = json.loads(raw)
            if symbol != body['pair'] or encoded(body) != raw or digest(body) != pin:
                raise ContractError('live_net_expiry_stock_projection_changed')
            if (revision, boundary) == (targets['revision'], targets['boundary']):
                if body['targets_sha256'] != targets['targets_sha256']:
                    raise ContractError('live_net_expiry_stock_projection_changed')
                current[symbol] = body
            else:
                preceding[symbol] = body
        if retain:
            for symbol, body in project_rule_expiry(targets, snapshot, self.venue,
                target_trade_ids=target_trade_ids, unknown_pairs=unknown, retained=current, preceding=preceding):
                connection.execute('INSERT INTO live_rule_expiry_projections VALUES (?,?,?,?,?,?,?)',
                    (self.gate.scope, targets['run_id'], symbol, targets['revision'], targets['boundary'],
                     encoded(body), digest(body)))
                current[symbol] = body
        return current

    def require_decision_endorsed(self, loaded, plan, connection=None, *, deadline=None, priced=None):
        """Last check before an ordinary decision's request, result, offer or publication (#1167).

        Slow reads come first: a renewed validation receipt must be equivalent to the basis on
        prepare's own same-decision terms (for a netted rule the archived basis receipt's pairs,
        otherwise the stored target's amounts). Then, after every slow read, the latest
        same-generation heartbeat and the clock are read last: no older than 20 s, before the
        earlier of plan valid_until and the caller's own deadline, still SIGNALS_EVALUATED for
        the same revision, boundary and decision, with a RETAINED validation that is the basis
        or the receipt just proven equivalent. Independent timed exits keep their own rules.

        With priced=(state, quantity_sha256), the same latest heartbeat must still report that
        disposition and quantity for the request (#1331): the Worker re-prices the published
        request every round, so a lot it has since recomputed is not stored, offered or
        published from an older reading.
        """
        if 'timed_exit' in plan:
            return
        state = self.base / 'state'
        basis = plan.get('validation_basis_sha256')
        proven = {basis}
        first = read_fixed(state / 'guardian_heartbeat.json', self.uid, 50_000)
        status = (first.get('live_rule_inputs') or {}).get('decision') or {}
        renewed = (status.get('native_validation') or {}).get('validation_sha256')
        if basis is not None and renewed is not None and renewed != basis:
            from executor.live_net_targets import NET_VALIDATION_ENVELOPE

            decision = read_fixed(state / 'live_rule_decision.json', self.uid, LIVE_SOURCE_BYTES)
            raw = read_fixed_bytes(self.base / 'control' / 'rule-revisions' / (plan['revision_sha256'] + '.json'),
                                   self.owner, LIVE_SOURCE_BYTES)
            if sha256(raw) != plan['revision_sha256'] or decision.get('decision_sha256') != plan['decision_sha256']:
                raise ContractError('live_net_worker_decision_changed')
            revision = json.loads(raw)
            _, receipt, amounts = self._native_rule_validation(loaded, decision, status, revision)
            netted = revision.get('validation_weights', {}).get('method') == NET_VALIDATION_ENVELOPE

            def same(c):
                if netted:
                    row = c.execute('''SELECT body FROM live_rule_validation_inputs
                        WHERE scope=? AND run_id=? AND validation_sha256=?''',
                        (self.gate.scope, plan['run_id'], basis)).fetchone()
                    return row is not None and json.loads(row[0])['pairs'] == json.loads(receipt)['pairs']
                row = c.execute('''SELECT body FROM live_rule_net_targets
                    WHERE scope=? AND run_id=? AND targets_sha256=?''',
                    (self.gate.scope, plan['run_id'], plan['targets_sha256'])).fetchone()
                return row is not None and json.loads(row[0]).get('validation_envelopes') == amounts

            if connection is not None:
                equivalent = same(connection)
            else:
                with closing(self.consumer.connect()) as reader:
                    equivalent = same(reader)
            if not equivalent:
                raise ContractError('live_net_worker_validation_changed')
            proven.add(renewed)
        heartbeat = read_fixed(state / 'guardian_heartbeat.json', self.uid, 50_000)
        now = self.clock()
        inputs = heartbeat.get('live_rule_inputs') or {}
        latest = inputs.get('decision') or {}
        validation = latest.get('native_validation') or {}
        limit = utc(plan['valid_until']) if deadline is None else min(utc(plan['valid_until']), deadline)
        if (heartbeat['run_id'] != loaded['run_id'] or heartbeat['process_start_ticks'] != loaded['process_start_ticks']
                or not timedelta(0) <= now - utc(heartbeat['at']) <= timedelta(seconds=20) or not now < limit
                or inputs.get('revision_sha256') != plan['revision_sha256'] or latest.get('state') != 'SIGNALS_EVALUATED'
                or latest.get('decision_sha256') != plan['decision_sha256'] or latest.get('boundary') != plan['boundary']
                or (basis is not None and (validation.get('state') != 'NATIVE_VALIDATION_RETAINED'
                                           or validation.get('validation_sha256') not in proven))):
            raise ContractError('live_net_worker_decision_changed')
        if priced is not None:
            receipt = latest.get('native_target_pricing') or {}
            if (receipt.get('state'), receipt.get('quantity_sha256')) != tuple(priced):
                raise ContractError('live_net_worker_quantity_changed')

    def first_net_order_publication(self, loaded, pricing, order, endorsed):
        """before_replace for an offer's first publication to the gate (#1331).

        Each call appends an attempt row first. If the last endorsement or the deadline check then
        refuses, the file is not replaced, and a refusal row for that same attempt is appended before
        the error goes on. The process identity assumes the deployed lifecycle: one Root writer, and
        a version switch or restart starts a new interpreter (Codex #1331 r2 F-2 boundary).
        An attempt without a refusal (a crash, a failed replace or a success) counts as possibly
        delivered, so its client ID is reconciled and never priced again.
        """
        def before_replace():
            with self.gate.tx() as connection:
                for statement in _NET_ORDER_PUBLICATION_TABLES:
                    connection.execute(statement)
                attempt = connection.execute(
                    'INSERT INTO live_rule_net_order_publish_attempts (scope,client_id,order_sha256,recorded_at) '
                    'VALUES (?,?,?,?)',
                    (self.gate.scope, order['client_order_id'], digest(order), stamp(self.clock()))).lastrowid
            try:
                self.require_decision_endorsed(loaded, pricing, deadline=utc(order['valid_until']),
                                               priced=('READY', endorsed))
                # Writing the attempt can take seconds (BEGIN IMMEDIATE, FULL sync). Every plan,
                # independent timed exits included, is checked against its own earliest deadline
                # after it, with the clock read last before the replace (Codex #1331 r2 F-4).
                if not self.clock() < min(utc(pricing['valid_until']), utc(order['valid_until'])):
                    raise ContractError('live_net_offer_expired_before_publication')
            except Exception as error:
                reason = str(error) if isinstance(error, ContractError) else type(error).__name__
                with self.gate.tx() as connection:
                    connection.execute('INSERT INTO live_rule_net_order_publish_refusals VALUES (?,?,?,?,?)',
                                       (attempt, self.gate.scope, order['client_order_id'], reason[:90],
                                        stamp(self.clock())))
                raise
        return before_replace

    def _net_offer_undelivered(self, connection, client, source):
        """True only with positive evidence that no copy of this client ID can have left Root.

        The offer must have been created by this Root process (which records every publication
        attempt), every attempt under the client ID must carry a refusal recorded before its file
        replace, and no account intent or fill may name the client ID.
        """
        if json.loads(source).get('delivery_ledger') != _NET_OFFER_PUBLISHER:
            return False
        tables = {name for name, in connection.execute(
            "SELECT name FROM sqlite_schema WHERE name IN ('live_rule_net_order_publish_attempts',"
            "'live_rule_net_order_publish_refusals','account_gate_intents','live_rule_entry_fills')")}
        if not {'live_rule_net_order_publish_attempts', 'live_rule_net_order_publish_refusals',
                'account_gate_intents'} <= tables:
            return False
        if connection.execute(
                'SELECT 1 FROM live_rule_net_order_publish_attempts a WHERE a.scope=? AND a.client_id=? '
                'AND NOT EXISTS (SELECT 1 FROM live_rule_net_order_publish_refusals r '
                'WHERE r.attempt=a.attempt AND r.scope=a.scope AND r.client_id=a.client_id)',
                (self.gate.scope, client)).fetchone():
            return False
        if connection.execute('SELECT 1 FROM account_gate_intents WHERE scope=? AND client_order_id=?',
                              (self.gate.scope, client)).fetchone():
            return False
        return not ('live_rule_entry_fills' in tables and connection.execute(
            'SELECT 1 FROM live_rule_entry_fills WHERE scope=? AND client_id=?', (self.gate.scope, client)).fetchone())

    def _endorsed_target_deadline(self, state, loaded, pin, control, decision, status, source):
        heartbeat = read_fixed(state / 'guardian_heartbeat.json', self.uid, 50_000)
        inputs = heartbeat.get('live_rule_inputs') or {}
        latest = inputs.get('decision') or {}
        validation = lambda value: value.get('native_validation') or {}
        if (heartbeat['run_id'] != loaded['run_id'] or heartbeat['process_start_ticks'] != loaded['process_start_ticks']
                or inputs.get('revision_sha256') != pin or latest.get('state') != 'SIGNALS_EVALUATED'
                or any(latest.get(key) != status.get(key) for key in ('boundary', 'decision_sha256'))
                or validation(latest).get('validation_sha256') != validation(status).get('validation_sha256')
                or validation(latest).get('state') != validation(status).get('state')):
            raise ContractError('live_net_worker_decision_changed')
        valid_until = min(utc(control['valid_until']), utc(decision['valid_until']),
                          utc(source['observed_at']) + timedelta(seconds=20),
                          utc(heartbeat['at']) + timedelta(seconds=20))
        if not max(utc(source['observed_at']), utc(heartbeat['at'])) <= self.clock() < valid_until:
            raise ContractError('live_net_original_account_basis_changed')
        return valid_until

    def _native_rule_validation(self, loaded, decision, status, revision):
        from executor.position_policy import live_validation_pairs, replay_live_validation_envelope

        evidence = status.get('native_validation') or {}
        if evidence.get('state') != 'NATIVE_VALIDATION_RETAINED':
            raise ContractError('live_net_worker_validation_unavailable')
        raw = read_fixed_bytes(self.base / 'state' / 'live_rule_validation.json', self.uid, LIVE_SOURCE_BYTES)
        value = json.loads(raw)
        scope = {key: decision[key] for key in ('run_id', 'writer_package_sha256', 'revision_sha256',
                                                'decision_sha256', 'boundary', 'valid_until', 'market_sha256')}
        scope.update(schema_version=1, process_start_ticks=loaded['process_start_ticks'],
                     writer_source_commit=self.cfg['source_commit'])
        pin = value['validation_sha256']
        bound = {key: value[key] for key in value if key != 'validation_sha256'}
        if (set(value) != {*scope, 'validation_sha256', 'pairs'}
                or any(value[key] != original for key, original in scope.items())
                or raw != encoded(value).encode() or pin != digest(bound) or pin != evidence.get('validation_sha256')
                or type(value['pairs']) is not dict or sorted(value['pairs']) != live_validation_pairs(revision, decision)):
            raise ContractError('live_net_worker_validation_changed')
        amounts = {}
        for pair, row in value['pairs'].items():
            amounts[pair] = (None if row == {'state': 'NATIVE_VALIDATION_UNAVAILABLE'}
                             else replay_live_validation_envelope(row))
        return pin, raw, amounts

    def _target_owned_trades(self, snapshot, root, worker):
        target_trades, uncertain = set(), set()
        for trade in snapshot['trades']:
            if not trade['is_open']:
                continue
            symbol = trade['pair']
            side = 'sell' if trade['is_short'] else 'buy'
            entries = [order for order in snapshot['orders'] if order['ft_trade_id'] == trade['id']
                       and order['ft_pair'] == symbol and order['ft_order_side'] == side]
            if not entries:
                uncertain.add(symbol)
                continue
            birth = min(entries, key=lambda row: row['id'])
            order_id = str(birth['order_id'])
            retained_target = root.execute('''SELECT 1 FROM account_gate_intents WHERE scope=? AND order_id=?
                AND json_type(body,'$.position_plan.live_target_order')='object' LIMIT 1''',
                (self.gate.scope,self.scoped_order_id(order_id,symbol))).fetchone()
            candidates = worker.execute('''SELECT r.body,w.seed FROM account_native_requests r
                LEFT JOIN live_wire_v1 w ON w.client_id=r.client_id
                WHERE r.order_id=? AND json_extract(r.body,'$.pair')=? LIMIT 2''', (order_id, symbol)).fetchall()
            if not candidates:
                if retained_target:
                    uncertain.add(symbol)
                continue
            try:
                request, seed = candidates[0]
                is_target = (retained_target is not None
                             or (json.loads(request).get('position_plan') or {}).get('live_target_order') is not None
                             or (seed is not None and json.loads(seed).get('live_target_order') is not None))
                if len(candidates) != 1:
                    raise ContractError('live_net_ambiguous_original_trade')
                if not is_target:
                    continue
                proof = self._target_entry_leg({'record':self.record}, trade, order_id,
                                                number(str(birth['amount'])), root, worker)
                if proof['state'] != 'ADOPTED' or proof['seed']['live_target_order']['action'] != 'OPEN':
                    raise ContractError('live_net_ambiguous_original_trade')
            except (ValueError, KeyError, TypeError, ArithmeticError):
                uncertain.add(symbol)
            else:
                target_trades.add(trade['id'])
        return target_trades, uncertain

    def _initial_validation_quotes(self, control, snapshot, decision, blocked, *, batch_book):
        from executor.freqtrade_supervisor import live_limit_market_metadata
        from executor.live_net_targets import NET_VALIDATION_ENVELOPE, validation_vote_sides

        if not control['new_entries_allowed'] or (batch_book is None and len(self.record['pairs']) > 3):
            return {}
        pin = decision['revision_sha256']
        raw = read_fixed_bytes(self.base / 'control' / 'rule-revisions' / (pin + '.json'), self.owner, LIVE_SOURCE_BYTES)
        if sha256(raw) != pin:
            raise ContractError('live_net_rule_revision_changed')
        revision = json.loads(raw)
        if revision.get('validation_weights', {}).get('method') != NET_VALIDATION_ENVELOPE:
            return {}
        active = blocked | {row['pair'] for row in snapshot['trades'] if row['is_open']}
        sides = {symbol: side for symbol, side in validation_vote_sides(revision, decision).items()
                 if symbol not in active and not number(self.venue['quantities'].get(symbol, '0'))}
        if not sides:
            return {}
        with self.consumer.connect() as connection:
            if (connection.execute("SELECT 1 FROM sqlite_schema WHERE name='live_rule_net_targets'").fetchone()
                    and connection.execute('''SELECT 1 FROM live_rule_net_targets
                    WHERE scope=? AND run_id=? AND revision=? AND boundary=?''',
                    (self.gate.scope, decision['run_id'], decision['revision'], decision['boundary'])).fetchone()):
                return {}
        try:
            metadata = live_limit_market_metadata(clock=self.clock)
        except (OSError, ValueError, HTTPException):
            return {}
        quotes = {}
        for symbol, side in sorted(sides.items()):
            try:
                quotes[symbol] = self._rule_limit_quote(symbol, side, metadata, batch_book=batch_book,
                                                        single_fallback=False)
            except (OSError, ValueError, HTTPException):
                continue
        return quotes

    def _reconcile_rule_decision(self, connection, targets, snapshot, trade_ids, unknown, now,
                                 loaded, *, retain):
        from executor.live_net_targets import reconcile_rule_targets, unavailable_rule_stocks

        unavailable, unsupported, affected = unavailable_rule_stocks(targets)
        effective, timed_limits, unproved = targets, {}, set()
        unknown = set(unknown)
        reduction_only = set()
        if loaded and loaded.get('live_rule_timed_exit_v1') is True:
            effective, timed_limits, unproved = self._timed_target_inputs(
                connection, targets, snapshot, now, unavailable=unavailable)
            unknown.update(unproved & affected)
            unavailable_stock = {symbol for member, symbols in targets.get('unavailable_rules', {}).items()
                                 for symbol in symbols if number(targets['contributions'][member].get(symbol, '0'))}
            reduction_only = {symbol for symbol in unsupported - unavailable_stock
                              if number(targets['targets'].get(symbol, '0')) <= 0}
        else:
            unknown.update(affected)
        expiry = self._expiry_projections(connection, targets, snapshot, trade_ids,
                                          unknown | unsupported, retain=retain)
        rows = reconcile_rule_targets(
            effective, snapshot, self.venue, target_trade_ids=trade_ids,
            unknown_pairs=unknown | (unsupported - reduction_only), expiry_projections=expiry,
            timed_limits=timed_limits, unproved_timed_stock=unproved,
            unavailable_short_reductions=reduction_only)
        return rows, effective, timed_limits

    def prepare_rule_net_targets(self, snapshot, control, loaded, *, sizes=None, target_trade_ids=None,
                                 validation_envelopes=None, price_initial=False, batch_book=None):
        """Record desired quantities and return a fresh reconciled net plan.

        The new weighted path takes one sourced quantity envelope per pair.
        Restart of the same decision uses the original envelope and sizes.
        """
        from executor.account_native_client import check_entry_control
        from executor.account_native_root import connect_ro
        from executor.freqtrade_consumer import _json
        from executor.live_net_targets import (NET_VALIDATION_ENVELOPE, _idle_validation_symbols,
                                              apply_rule_decision,
                                              validation_resets_after_protection)

        now = self.clock()
        check_entry_control(self.record, control, now=now)
        source = control['live_venue']
        if (self.venue is None or source['source_sha256'] != self.venue_source_sha256
                or source['observed_at'] != self.venue['observed_at']
                or not timedelta(0) <= now - utc(source['observed_at']) <= timedelta(seconds=20)
                or control['reconciliation'] != 'PASS' or source['reconciliation']['reconciled'] is not True
                or snapshot['snapshot_sha256'] != control['snapshot_sha256']
                or snapshot['snapshot_sha256'] != sha256(_json({'trades': snapshot['trades'], 'orders': snapshot['orders']}))):
            raise ContractError('live_net_original_account_basis_changed')
        pin = control.get('live_rule_revision_sha256')
        published = self.published_rule_control(control)
        exit_only = control.get('live_rule_exit_only_packages', [])
        if (pin is None or published.get('live_rule_revision_sha256') != pin
                or exit_only != published.get('live_rule_exit_only_packages', [])
                or any(control.get(key) for key in ('live_retirement', 'live_retirement_hold', 'live_retirement_error'))):
            raise ContractError('live_net_rule_revision_unavailable')
        state = self.base / 'state'
        heartbeat = read_fixed(state / 'guardian_heartbeat.json', self.uid, 50_000)
        inputs = heartbeat.get('live_rule_inputs') or {}
        decision_status = inputs.get('decision') or {}
        if (loaded['run_id'] != self.record['run_id'] or heartbeat['run_id'] != loaded['run_id']
                or heartbeat['process_start_ticks'] != loaded['process_start_ticks']
                or not timedelta(0) <= now - utc(heartbeat['at']) <= timedelta(seconds=20)
                or inputs.get('revision_sha256') != pin or decision_status.get('state') != 'SIGNALS_EVALUATED'):
            raise ContractError('live_net_worker_decision_unavailable')
        decision = read_fixed(state / 'live_rule_decision.json', self.uid, LIVE_SOURCE_BYTES)
        if (decision.get('revision_sha256') != pin or decision['decision_sha256'] != decision_status['decision_sha256']
                or decision['boundary'] != decision_status['boundary']):
            raise ContractError('live_net_worker_decision_changed')

        existing_offer = (control.get('live_target_order') or {}) if control.get('live_rule_execution') == 'SIGNED_NET_TARGET_V1' else {}
        continuing = None
        with closing(connect_ro(state / 'entry_attempts.sqlite3', self.uid)) as worker:
            worker.execute('BEGIN')
            cursor = worker.execute('SELECT revision_sha256 FROM live_rule_cursor WHERE run_id=?',
                                    (self.record['run_id'],)).fetchone()
            if cursor != (pin,):
                raise ContractError('live_net_worker_cursor_changed')
            # Include original submit/lookup states that may be absent from the
            # open-order index, including a response awaiting native attachment.
            unknown = {row[0] for row in worker.execute('''SELECT json_extract(body,'$.symbol')
                FROM live_wire_v1 WHERE state IN ('PREPARED','SUBMITTING','UNKNOWN','RETURNED')''')}
            requests = worker.execute('''SELECT client_id,body,phase FROM account_native_requests
                WHERE phase IN ('REQUESTED','ARMED','CREATE_ATTEMPTED','UNKNOWN')''')
            for client, raw, phase in requests:
                request = json.loads(raw)
                if (client == existing_offer.get('client_order_id') and phase in ('REQUESTED','ARMED')
                        and (request.get('position_plan') or {}).get('live_target_order') == existing_offer):
                    continuing = client
                else:
                    unknown.add(request['pair'])
        if not unknown <= set(self.record['pairs']):
            raise ContractError('live_net_unresolved_order_pair_unknown')
        initial_quotes = (self._initial_validation_quotes(control, snapshot, decision, unknown, batch_book=batch_book)
                          if price_initial else {})
        run = self.record['run_id']
        valid_until = min(utc(control['valid_until']), utc(decision['valid_until']),
                          utc(source['observed_at']) + timedelta(seconds=20),
                          utc(heartbeat['at']) + timedelta(seconds=20))
        with self.gate.tx() as connection:
            now = self.clock()
            check_entry_control(self.record, control, now=now)
            protected = read_fixed(self.base / 'control' / 'entry_gate.json', self.owner, 50_000)
            if protected != control or not max(utc(source['observed_at']), utc(heartbeat['at'])) <= now < valid_until:
                raise ContractError('live_net_original_account_basis_changed')
            current = connection.execute('''SELECT p.revision_sha256,r.body
                FROM live_rule_publications p JOIN live_rule_revisions r
                ON r.scope=p.scope AND r.revision=p.revision AND r.revision_sha256=p.revision_sha256
                WHERE p.scope=? AND p.run_id=? ORDER BY p.revision DESC LIMIT 1''',
                                         (self.gate.scope, run)).fetchone()
            if current is None or current[0] != pin:
                raise ContractError('live_net_rule_revision_changed')
            if connection.execute('SELECT status FROM runs WHERE run_id=?', (run,)).fetchone() != ('RUNNING',):
                raise ContractError('live_net_original_writer_changed')
            if target_trade_ids is None:
                with closing(connect_ro(state / 'entry_attempts.sqlite3', self.uid)) as worker:
                    worker.execute('BEGIN')
                    target_trade_ids, uncertain_trades = self._target_owned_trades(snapshot, connection, worker)
                unknown.update(uncertain_trades)
            open_trades = {(trade['pair'], trade['id']) for trade in snapshot['trades'] if trade['is_open']}
            accounted = {(order['ft_pair'], self.scoped_order_id(order['order_id'], order['ft_pair']))
                         for order in snapshot['orders']
                         if (order['ft_pair'], order['ft_trade_id']) in open_trades
                         and (order['ft_is_open'] or number(str(order.get('filled') or 0)) > 0)}
            held = connection.execute('''SELECT json_extract(body,'$.pair'),state,order_id,client_order_id,body
                FROM account_gate_intents WHERE scope=?
                AND state IN ('RESERVED','SUBMITTING','UNKNOWN','ORDER_KNOWN')''', (self.gate.scope,))
            for symbol, status, order_id, client, raw in held:
                if type(symbol) is not str:
                    raise ContractError('live_net_unresolved_order_pair_unknown')
                if (client == continuing and status in ('RESERVED','SUBMITTING')
                        and not order_id and (json.loads(raw).get('position_plan') or {}).get('live_target_order') == existing_offer):
                    continue
                if status != 'ORDER_KNOWN' or (symbol, order_id) not in accounted:
                    unknown.add(symbol)
            connection.execute('''CREATE TABLE IF NOT EXISTS live_rule_net_targets (
                scope TEXT NOT NULL, run_id TEXT NOT NULL, boundary TEXT NOT NULL, revision INTEGER NOT NULL,
                targets_sha256 TEXT NOT NULL, body TEXT NOT NULL,
                PRIMARY KEY (scope,run_id,boundary,revision))''')
            prior = connection.execute('''SELECT targets_sha256,body FROM live_rule_net_targets
                WHERE scope=? AND run_id=? ORDER BY revision DESC,boundary DESC LIMIT 1''',
                                       (self.gate.scope, run)).fetchone()
            previous = json.loads(prior[1]) if prior else None
            if prior is not None and (prior[0] != previous['targets_sha256'] or prior[1] != encoded(previous)):
                raise ContractError('live_net_previous_target_changed')
            revision = json.loads(current[1])
            same = previous is not None and previous['decision_sha256'] == decision['decision_sha256']
            netted = revision.get('validation_weights', {}).get('method') == NET_VALIDATION_ENVELOPE
            if netted and not same and not price_initial:
                raise ContractError('live_net_initial_quote_required')
            validation_pin = None
            archived = None
            if 'validation_weights' in revision and loaded.get('live_rule_native_validation_v1') is True:
                receipt_pin, raw, amounts = self._native_rule_validation(loaded, decision, decision_status, revision)
                if validation_envelopes is not None and validation_envelopes != amounts:
                    raise ContractError('live_net_worker_validation_changed')
                validation_envelopes = amounts
                validation_pin = previous.get('validation_basis_sha256') if same else receipt_pin
                if same and (not validation_pin or (not netted and previous.get('validation_envelopes') != amounts)):
                    raise ContractError('live_net_worker_validation_changed')
                connection.execute('''CREATE TABLE IF NOT EXISTS live_rule_validation_inputs (
                    scope TEXT NOT NULL, run_id TEXT NOT NULL, validation_sha256 TEXT NOT NULL, body BLOB NOT NULL,
                    PRIMARY KEY (scope,run_id,validation_sha256))''')
                if not same:
                    connection.execute('INSERT INTO live_rule_validation_inputs VALUES (?,?,?,?)',
                                       (self.gate.scope, run, receipt_pin, raw))
                original = connection.execute('''SELECT body FROM live_rule_validation_inputs
                    WHERE scope=? AND run_id=? AND validation_sha256=?''',
                    (self.gate.scope, run, validation_pin)).fetchone()
                if original is None:
                    raise ContractError('live_net_worker_validation_original_missing')
                archived = json.loads(original[0])
                if (archived['validation_sha256'] != validation_pin
                        or digest({k: v for k, v in archived.items() if k != 'validation_sha256'}) != validation_pin):
                    raise ContractError('live_net_worker_validation_original_changed')
                if netted and same and archived['pairs'] != json.loads(raw)['pairs']:
                    raise ContractError('live_net_worker_validation_changed')
            if 'validation_weights' in revision and validation_envelopes is None and same:
                validation_envelopes = previous.get('validation_envelopes')
            if sizes is None and 'validation_weights' not in revision:
                if not same or 'sizes' not in previous:
                    raise ContractError('live_net_new_entry_sizes_required')
                sizes = previous['sizes']
            idle_validation_pairs = None
            protection_resets = None
            order_quotes = None
            expired_quote_resets = ()
            witnessed_projections = {}
            if netted:
                from executor.live_net_targets import validation_vote_sides
                from executor.position_policy import replay_live_validation_envelope

                if same:
                    idle_validation_pairs = previous.get('idle_validation_pairs')
                    protection_resets = previous.get('protection_resets')
                    order_quotes = previous.get('initial_order_quotes')
                    expired_quote_resets = previous.get('expired_quote_resets', ())
                    validation_envelopes = previous.get('validation_envelopes')
                else:
                    occupied = (unknown | {symbol for symbol, _ in open_trades}
                                | {symbol for symbol, holding in self.venue['quantities'].items() if number(holding)}
                                | {pair(order['symbol']) for order in self.venue['open_orders']})
                    if existing_offer:
                        occupied.add(existing_offer['pair'])
                    order_quotes = dict((previous or {}).get('initial_order_quotes', {}))
                    for symbol, trade_id in open_trades:
                        if trade_id in target_trade_ids and symbol not in unknown:
                            order_quotes.pop(symbol, None)
                    witnessed = {}
                    for symbol in (initial_quotes.keys() & (archived or {}).get('pairs', {}).keys()) - occupied:
                        quote, originals = initial_quotes[symbol]
                        if not utc(quote['observed_at']) <= now < utc(quote['valid_until']):
                            continue
                        try:
                            amount = replay_live_validation_envelope(archived['pairs'][symbol], quote=quote)
                        except (ValueError, KeyError, TypeError, ArithmeticError):
                            continue
                        witnessed[symbol] = (amount, quote, originals)
                    protection_resets = validation_resets_after_protection(
                        previous, snapshot, witnessed, utc(decision['boundary']))
                    expired_quote_resets = sorted(symbol for symbol in witnessed.keys() & order_quotes.keys()
                                                  if utc(order_quotes[symbol]['valid_until']) <= utc(decision['boundary']))
                    cleared = set(protection_resets) | set(expired_quote_resets)
                    validation_envelopes = dict(validation_envelopes or {})
                    initial_sides = validation_vote_sides(revision, decision)
                    # Witnesses already exclude live exposure, offers and unresolved orders.
                    # Existing quotes and any native trade history keep their own reset rules.
                    candidates = (witnessed.keys() & initial_sides.keys()
                                  & (previous or {}).get('expiry_inputs', {}).keys()) - order_quotes.keys()
                    if candidates:
                        candidates -= {trade['pair'] for trade in snapshot['trades']}
                        candidates -= {order['ft_pair'] for order in snapshot['orders']}
                    if candidates:
                        projections = self._expiry_projections(connection, previous, snapshot,
                                                               target_trade_ids, unknown, retain=False)
                        witnessed_projections = {s: projections[s] for s in candidates if s in projections}
                    idle_validation_pairs = sorted(_idle_validation_symbols(
                        previous, validation_envelopes.keys() - occupied, cleared,
                        witnessed_projections=witnessed_projections))
                    retained_sources = {}
                    for symbol in idle_validation_pairs:
                        if symbol not in initial_sides:
                            continue
                        if symbol not in witnessed:
                            validation_envelopes[symbol] = None
                            continue
                        amount, quote, originals = witnessed[symbol]
                        retained_sources.update((item['raw_sha256'], item) for item in originals)
                        validation_envelopes[symbol] = amount
                        order_quotes[symbol] = quote
                    if retained_sources:
                        self._retain_rule_limit_originals(retained_sources.values())
            targets = apply_rule_decision(revision, decision, sizes, previous, now=now,
                                          exit_only_packages=exit_only, validation_envelopes=validation_envelopes,
                                          validation_basis_sha256=validation_pin,
                                          idle_validation_pairs=idle_validation_pairs,
                                          protection_resets=protection_resets, initial_order_quotes=order_quotes,
                                          expired_quote_resets=expired_quote_resets,
                                          witnessed_projections=witnessed_projections)
            if targets is not previous:
                connection.execute('INSERT INTO live_rule_net_targets VALUES (?,?,?,?,?,?)',
                                   (self.gate.scope, run, targets['boundary'], targets['revision'],
                                    targets['targets_sha256'], encoded(targets)))
            rows, _, _ = self._reconcile_rule_decision(
                connection, targets, snapshot, target_trade_ids, unknown, now, loaded, retain=True)
            if targets is not previous:
                # The work above can outlast the first heartbeat or the window (#1167). A new
                # target commits only if the latest same-generation heartbeat still endorses
                # this decision, with its validity recomputed from that heartbeat.
                valid_until = self._endorsed_target_deadline(state, loaded, pin, control, decision,
                                                             decision_status, source)
        basis = {'run_id': run, 'writer_package_sha256': self.record['package_sha256'],
                 'revision_sha256': pin, 'targets_sha256': targets['targets_sha256'],
                 'decision_sha256': targets['decision_sha256'],
                 'boundary': decision['boundary'], 'valid_until': stamp(valid_until),
                 'native_snapshot_sha256': snapshot['snapshot_sha256'], 'venue_source_sha256': source['source_sha256'],
                 'pairs': rows}
        if validation_pin is not None:
            basis['validation_basis_sha256'] = validation_pin
        if order_quotes is not None:
            basis['initial_order_quotes'] = order_quotes
        return dict(basis, net_plan_sha256=digest(basis))

    def _rule_limit_quote(self, symbol, side, market_metadata=None, *, batch_book=None, single_fallback=True):
        from executor.freqtrade_supervisor import live_limit_market, live_limit_market_metadata

        metadata = market_metadata if market_metadata is not None else live_limit_market_metadata(clock=self.clock)
        if batch_book is not None:
            try:
                market = live_limit_market(symbol, metadata, clock=self.clock, batch_book=batch_book)
            except ContractError:
                if not single_fallback:
                    raise
                market = live_limit_market(symbol, metadata, clock=self.clock)
        else:
            market = live_limit_market(symbol, metadata, clock=self.clock)
        book = market['book_source']
        return ({'pair': symbol, 'side': side, 'order_type': 'limit',
                 'rate': market['bid'] if side == 'buy' else market['ask'],
                 'source_sha256': book['raw_sha256'], 'observed_at': market['observed_at'],
                 'valid_until': market['valid_until'], 'metadata_sha256': market['metadata_sha256'],
                 'market': market['market']}, (metadata,book))

    def _retain_rule_limit_originals(self, originals):
        from executor.freqtrade_supervisor import _USD_M_METADATA_MAX_BYTES

        directory = Path(self.consumer.directory) / 'live_sources'
        written = []
        for receipt in originals:
            body = receipt['raw']
            pin = receipt['raw_sha256']
            if sha256(body) != pin or len(body) > _USD_M_METADATA_MAX_BYTES:
                raise ContractError('live_net_offer_market_source')
            path = directory / (pin + '.limit-market.json')
            if not path.exists():
                atomic_bytes(path, body, maximum=_USD_M_METADATA_MAX_BYTES)
            if read_fixed_bytes(path, self.owner, _USD_M_METADATA_MAX_BYTES) != body:
                raise ContractError('live_net_offer_market_source')
            written.append({key:value for key,value in receipt.items() if key != 'raw'})
        return written

    def _pricing_revision_current(self, connection, run, pin):
        published = connection.execute('''SELECT revision_sha256 FROM live_rule_publications
            WHERE scope=? AND run_id=? ORDER BY revision DESC LIMIT 1''',(self.gate.scope,run)).fetchone()
        return (published == (pin,) and connection.execute('SELECT status FROM runs WHERE run_id=?',
                                                          (run,)).fetchone() == ('RUNNING',))

    def _rule_entry_records(self, connection, snapshot, pairs):
        from executor.live_net_targets import entry_fill_custody
        from executor.live_timed_exit import timed_stock

        run = self.record['run_id']
        if not pairs or not connection.execute("SELECT 1 FROM sqlite_schema WHERE name='live_rule_entry_fills'").fetchone():
            return {}
        natives = {(order['ft_pair'],str(order['order_id'])):order for order in snapshot['orders']}
        records = {}
        slots = ','.join('?' for _ in pairs)
        for symbol, fill_pin, raw_fill, offer_pin, raw_offer, raw_revision in connection.execute('''
            SELECT f.pair,f.proof_sha256,f.body,o.order_sha256,o.body,r.body FROM live_rule_entry_fills f
            JOIN live_rule_net_order_offers o ON o.scope=f.scope AND o.client_id=f.client_id
            JOIN live_rule_revisions r ON r.scope=f.scope AND r.revision_sha256=json_extract(o.body,'$.revision_sha256')
            WHERE f.scope=? AND f.run_id=? AND f.pair IN (''' + slots + ')', (self.gate.scope,run,*sorted(pairs))):
            proof, offer, original = map(json.loads,(raw_fill,raw_offer,raw_revision))
            native = natives.get((symbol,proof['order_id']))
            if native is None:
                continue
            if (digest(proof) != fill_pin or digest(offer) != offer_pin or digest(original) != offer['revision_sha256']
                    or original['writer_run_id'] != run or offer['run_id'] != run or offer['pair'] != symbol
                    or offer['writer_package_sha256'] != self.record['package_sha256']
                    or not entry_fill_custody(proof,offer,native)):
                records[(symbol, native['ft_trade_id'])] = None
                continue
            key = (symbol,proof['trade_id'])
            lots = records.setdefault(key, {})
            if lots is None:
                continue
            members = {member['package_sha256']: member.get('holding_duration_hours') for member in original['rules']}
            if not proof['rules'].keys() <= members.keys():
                records[key] = None
                continue
            lots[native['id']] = [timed_stock(offer,proof,package,members[package]) for package in proof['rules']]
        return records

    def _owned_rule_lots(self, connection, snapshot, symbol, trade_id, records):
        """Reconstruct owned lots from sealed buy fills and original sale offers."""
        from fractions import Fraction
        from executor.live_timed_exit import subtract_sale

        available = records.get((symbol,trade_id), {})
        if available is None:
            return None
        stock = {}
        try:
            for native in sorted(snapshot['orders'],key=lambda row: row['id']):
                if native['ft_trade_id'] != trade_id or native['ft_pair'] != symbol:
                    continue
                if native['ft_order_side'] == 'buy':
                    stock.update((lot['source_sha256'],lot) for lot in available.get(native['id'],()))
                    continue
                quantity = Fraction(number(str(native['filled'] or 0)))
                if not stock or not quantity:
                    continue
                row = self.venue_orders.get((symbol,str(native['order_id'])))
                if not row or not row['complete'] or native['ft_is_open']:
                    return None
                order = row['order']
                client = order['clientOrderId']
                frozen = connection.execute('''SELECT order_sha256,body,source FROM live_rule_net_order_offers
                    WHERE scope=? AND client_id=?''',(self.gate.scope,client)).fetchone()
                if not frozen:
                    return None
                offer, source = map(json.loads, frozen[1:])
                basis = source.get('exit_attribution_basis')
                if (basis is None or frozen != (digest(offer),encoded(offer),encoded(source))
                        or basis['order_sha256'] != frozen[0] or basis['lots_sha256'] != digest(basis['lots'])
                        or offer['run_id'] != self.record['run_id'] or offer['writer_package_sha256'] != self.record['package_sha256']
                        or offer['pair'] != symbol or offer['trade_id'] != trade_id or offer['client_order_id'] != client
                        or offer['action'] not in ('REDUCE','CLOSE') or offer['reduce_only'] is not True or offer['side'] != 'sell'
                        or native['ft_order_side'] != 'sell' or order['side'] != 'SELL' or order['reduceOnly'] is not True
                        or str(order['orderId']) != str(native['order_id']) or pair(order['symbol']) != symbol
                        or Fraction(number(order['origQty'])) != Fraction(number(offer['amount']))
                        or not 0 < quantity == Fraction(number(order['executedQty'])) <= Fraction(number(offer['amount']))
                        or sum((Fraction(number(fill['qty'])) for fill in row['fills']),Fraction(0)) != quantity):
                    return None
                subtract_sale(stock,basis['lots'],quantity)
        except (ValueError, KeyError, TypeError, ArithmeticError):
            return None
        return stock

    @staticmethod
    def _expired_entry_packages(targets, trade_ids, records, now):
        live_signals = {}
        for symbol, trade_id in trade_ids.items():
            current = records.get((symbol,trade_id)) or {}
            live_signals[symbol] = {(lot['package'],lot['signal_at']) for lots in current.values() for lot in lots}
        expired = {}
        for (symbol,trade_id), entries in records.items():
            if entries is None:
                continue
            for record in (lot for lots in entries.values() for lot in lots if lot['due_at'] is not None):
                package = record['package']
                boundary = targets.get('entry_boundaries',{}).get(package,{}).get(symbol)
                due = utc(record['due_at'])
                if not boundary or not utc(record['signal_at']) <= utc(boundary) <= due <= now:
                    continue
                # A distinct signal that already bought into the current trade
                # has its own clock. Closing the old trade alone grants nothing.
                replacement = trade_ids.get(symbol) not in (None,trade_id)
                if (replacement and (package,boundary) in live_signals.get(symbol,())
                        and utc(record['signal_at']) < utc(boundary)):
                    continue
                expired.setdefault(symbol,set()).add(package)
        return expired

    def _timed_target_inputs(self, connection, targets, snapshot, now, *, unavailable=None):
        """Limit old desired contributions to their surviving original stock."""
        from fractions import Fraction

        intended = targets['contributions']
        unavailable = unavailable or {}
        for symbol, packages in unavailable.items():
            if not packages or not set(packages) <= intended.keys():
                raise ContractError('live_rule_unavailable_scope_changed')
            if any(number(intended[package].get(symbol,'0')) <= 0 for package in packages):
                raise ContractError('live_rule_unavailable_stock_unsupported')
        watched = {symbol for cells in intended.values() for symbol,value in cells.items() if number(value)>0}
        if not watched:
            return targets, {}, set()
        records = self._rule_entry_records(connection,snapshot,watched)
        trade_ids = {trade['pair']:trade['id'] for trade in snapshot['trades'] if trade['is_open']}
        expired = self._expired_entry_packages(targets,trade_ids,records,now)
        timed_expired = {symbol:set(packages) for symbol,packages in expired.items()}
        for symbol, packages in unavailable.items():
            if symbol not in watched:
                raise ContractError('live_rule_unavailable_scope_changed')
            expired.setdefault(symbol,set()).update(packages)
        limits, unproved = {}, set()
        for symbol, packages in expired.items():
            packages = set(packages)
            missing = set(unavailable.get(symbol, ()))
            if missing and any(number(cells.get(symbol,'0')) < 0 for cells in intended.values()):
                unproved.add(symbol)
                packages = timed_expired.get(symbol, set())
                missing.clear()
                if not packages:
                    continue
            trade_id = trade_ids.get(symbol)
            holding = number(self.venue['quantities'].get(symbol,'0'))
            if holding and trade_id is None:
                unproved.add(symbol)
                continue
            stock = (self._owned_rule_lots(connection,snapshot,symbol,trade_id,records)
                     if trade_id is not None and holding > 0 else {})
            if stock is None:
                unproved.add(symbol)
                continue
            owned = {}
            for lot in stock.values():
                member = lot['package']
                owned[member] = owned.get(member,Fraction(0)) + Fraction(*lot['quantity'])
            # Unlike an expired clock, unavailable input cannot authorize
            # assigning unproved existing stock to the unavailable member.
            if missing and sum(owned.values(), Fraction(0)) != Fraction(holding):
                unproved.add(symbol)
                packages = timed_expired.get(symbol, set())
                if not packages:
                    continue
            for member in packages:
                amount = owned.get(member,Fraction(0))
                # Round retained stock up before deriving a reduction.
                units = -(-amount.numerator*10**18//amount.denominator)
                maximum = Decimal(units).scaleb(-18).normalize()
                if maximum < number(intended[member].get(symbol,'0')):
                    limits.setdefault(symbol,{})[member] = format(maximum,'f')
        if not limits:
            return targets, limits, unproved
        contributions = {member:dict(cells) for member,cells in intended.items()}
        quantities = dict(targets['targets'])
        for symbol, limited in limits.items():
            for member, maximum in limited.items():
                contributions[member][symbol] = maximum
            reduced = sum((number(cells.get(symbol,'0')) for cells in contributions.values()),Decimal(0))
            holding = number(self.venue['quantities'].get(symbol,'0'))
            # Retiring a long intent can spare an existing short, but cannot
            # authorize new short exposure beyond the original net target.
            floor = min(number(quantities.get(symbol,'0')),holding,Decimal(0))
            quantities[symbol] = str(max(reduced,floor))
        return dict(targets,contributions=contributions,targets=quantities), limits, unproved

    def _entry_inventory(self, connection, snapshot, offer, limits):
        """Freeze the actual owned position against which an offer increases a rule."""
        from fractions import Fraction

        if offer['side'] != 'buy':
            return None
        symbol, trade_id = offer['pair'], offer['trade_id']
        records = self._rule_entry_records(connection,snapshot,{symbol})
        stock = {} if trade_id is None else self._owned_rule_lots(connection,snapshot,symbol,trade_id,records)
        if stock is None:
            return None
        before = {}
        for lot in stock.values():
            member = lot['package']
            before[member] = before.get(member,Fraction(0)) + Fraction(*lot['quantity'])
        if sum(before.values()) != Fraction(number(offer['position_quantity'])):
            return None
        return {'offer_sha256':digest(offer),'snapshot_sha256':snapshot['snapshot_sha256'],
                'lots_sha256':digest(stock),'timed_limits':limits,
                'shares':{p:[q.numerator,q.denominator] for p,q in before.items()}}

    def _timed_rule_plan(self, connection, snapshot, control, loaded, *, pair_name=None, refused=()):
        from executor.account_native_client import check_entry_control
        from executor.account_native_root import connect_ro
        from executor.live_timed_exit import due_reduction

        if (loaded.get('live_rule_timed_exit_v1') is not True or control.get('reconciliation') != 'PASS'
                or not self.reconciled or control.get('live_rule_execution') != 'SIGNED_NET_TARGET_V1'
                or any(control.get(key) for key in ('live_retirement', 'live_retirement_hold', 'live_retirement_error'))
                or control.get('snapshot_sha256') != snapshot['snapshot_sha256']
                or control.get('live_venue', {}).get('source_sha256') != self.venue_source_sha256
                or not any(trade['is_open'] and not trade['is_short'] for trade in snapshot['trades'])):
            return None
        active = {row['pair'] for row in snapshot['trades'] if row['is_open'] and not row['is_short']}
        records = self._rule_entry_records(connection,snapshot,active)
        if not records:
            return None
        now = self.clock()
        check_entry_control(self.record, control, now=now)
        run, revision = self.record['run_id'], control.get('live_rule_revision_sha256')
        if loaded.get('run_id') != run or not self._pricing_revision_current(connection,run,revision):
            return None
        source_at = utc(control['live_venue']['observed_at'])
        until = min(utc(control['valid_until']), source_at+timedelta(seconds=20))
        if not source_at <= now < until:
            return None
        with closing(connect_ro(self.base/'state'/'entry_attempts.sqlite3', self.uid)) as worker:
            worker.execute('BEGIN')
            if worker.execute('SELECT revision_sha256 FROM live_rule_cursor WHERE run_id=?',(run,)).fetchone() != (revision,):
                return None
            managed, unknown = self._target_owned_trades(snapshot, connection, worker)
            unknown.update(row[0] for row in worker.execute('''SELECT json_extract(body,'$.symbol') FROM live_wire_v1
                WHERE state IN ('PREPARED','SUBMITTING','UNKNOWN','RETURNED')'''))
            unknown.update(row[0] for row in worker.execute('''SELECT json_extract(body,'$.pair') FROM account_native_requests
                WHERE phase IN ('REQUESTED','ARMED','CREATE_ATTEMPTED','UNKNOWN')'''))
        unknown.update(row[0] for row in connection.execute('''SELECT json_extract(body,'$.pair') FROM account_gate_intents
            WHERE scope=? AND state IN ('RESERVED','SUBMITTING','UNKNOWN','ORDER_KNOWN')''',(self.gate.scope,)))
        if not unknown <= set(self.record['pairs']):
            return None
        open_pairs = {pair(order['symbol']) for order in self.venue['open_orders']}
        for trade in sorted(snapshot['trades'], key=lambda row: (row['pair'], row['id'])):
            symbol, trade_id = trade['pair'], trade['id']
            if ((pair_name is not None and symbol != pair_name) or trade_id not in managed
                    or trade['is_short'] or symbol in unknown or symbol in open_pairs):
                continue
            orders = {str(order['order_id']):order for order in snapshot['orders'] if order['ft_trade_id']==trade_id}
            if any(order['ft_is_open'] for order in orders.values()):
                continue
            stock = self._owned_rule_lots(connection,snapshot,symbol,trade_id,records)
            if not stock:
                continue
            holding = self.venue['quantities'].get(symbol,'0')
            due = due_reduction(stock, holding, now)
            if due is None:
                continue
            terms, lots = due
            target = terms['target_quantity']
            boundary = now.replace(second=0,microsecond=0)
            proof = dict(terms,pair=symbol,trade_id=trade_id,holding=holding,boundary=stamp(boundary))
            pin = digest(proof)
            if pin in refused:
                continue
            row = dict(state='CLOSE' if not number(target) else 'REDUCE',trade_id=trade_id,
                       order_ids=[],position_quantity=holding,target_quantity=target,
                       effective_target_quantity=target,in_flight_quantity='0',
                       residual_quantity=str(-number(terms['quantity'])))
            plan = dict(run_id=run,writer_package_sha256=self.record['package_sha256'],revision_sha256=revision,
                        decision_sha256=pin,targets_sha256=pin,boundary=stamp(boundary),valid_until=stamp(until),
                        native_snapshot_sha256=snapshot['snapshot_sha256'],venue_source_sha256=self.venue_source_sha256,
                        validation_basis_sha256=pin,timed_exit=proof,exit_lots=lots,pairs={symbol:row})
            return dict(plan,net_plan_sha256=digest(plan))
        return None

    def stage_rule_net_pricing(self, snapshot, control, loaded, *, batch_book=None):
        """Send one frozen public limit and net difference to the same SDK for calculation."""
        from executor.live_net_targets import target_client_id

        if (control.get('live_rule_execution') != 'SIGNED_NET_TARGET_V1' or control.get('live_target_order')
                or loaded.get('live_rule_native_validation_v1') is not True):
            return None
        with self.consumer.connect() as connection:
            refused = set()
            if loaded.get('live_rule_timed_exit_v1') is True and connection.execute(
                    "SELECT 1 FROM sqlite_schema WHERE name='live_rule_pricing_results'").fetchone():
                boundary = stamp(self.clock().replace(second=0,microsecond=0))
                refused = {pin for pin, in connection.execute('''SELECT r.decision_sha256 FROM live_rule_pricing_requests r
                    JOIN live_rule_pricing_results v USING(scope,run_id,pricing_sha256)
                    WHERE r.scope=? AND r.run_id=? AND json_extract(r.body,'$.boundary')=?
                    AND json_type(r.body,'$.timed_exit')='object' AND v.state<>'READY' ''',
                    (self.gate.scope,self.record['run_id'],boundary))}
            plan = self._timed_rule_plan(connection,snapshot,control,loaded,refused=refused)
        if plan is None:
            plan = self.prepare_rule_net_targets(snapshot, control, loaded, price_initial=True, batch_book=batch_book)
        key = (self.gate.scope,plan['run_id'],plan['decision_sha256'])
        actions = ['CLOSE','REDUCE']
        if control['new_entries_allowed']:
            actions.extend(('ADD','OPEN'))
        clients = {symbol:target_client_id(plan, symbol) for symbol,delta in plan['pairs'].items()
                   if delta['state'] in actions}
        with self.gate.tx() as connection:
            connection.execute('''CREATE TABLE IF NOT EXISTS live_rule_pricing_requests (
                scope TEXT NOT NULL, run_id TEXT NOT NULL, decision_sha256 TEXT NOT NULL, pair TEXT NOT NULL,
                pricing_sha256 TEXT NOT NULL, body TEXT NOT NULL, PRIMARY KEY(scope,run_id,pricing_sha256))''')
            connection.execute('''CREATE TABLE IF NOT EXISTS live_rule_pricing_results (
                scope TEXT NOT NULL, run_id TEXT NOT NULL, pricing_sha256 TEXT NOT NULL, state TEXT NOT NULL, body BLOB NOT NULL,
                PRIMARY KEY (scope,run_id,pricing_sha256))''')
            if not self._pricing_revision_current(connection, plan['run_id'], plan['revision_sha256']):
                return None
            preceding, priced, offers = {}, {}, {}
            for symbol,pin,raw,status in connection.execute('''SELECT r.pair,r.pricing_sha256,r.body,v.state
                FROM live_rule_pricing_requests r LEFT JOIN live_rule_pricing_results v
                ON r.scope=v.scope AND r.run_id=v.run_id AND r.pricing_sha256=v.pricing_sha256
                WHERE r.scope=? AND r.run_id=? AND r.decision_sha256=? ORDER BY r.rowid DESC''',key):
                preceding.setdefault(symbol,(pin,raw,status))
                priced[pin] = (pin,raw,status)
            if clients and connection.execute("SELECT 1 FROM sqlite_schema WHERE name='live_rule_net_order_offers'").fetchone():
                placeholders = ','.join('?' for _ in clients)
                offers = {client:(pin,raw,source) for client,pin,raw,source in connection.execute('''
                    SELECT client_id,order_sha256,body,source FROM live_rule_net_order_offers
                    WHERE scope=? AND client_id IN (''' + placeholders + ')', (self.gate.scope, *clients.values()))}
            # An offer that expired before any copy of it could leave Root no longer holds the
            # window (#1331); anything delivered, or with unknown delivery, is reconciled instead.
            undelivered = {client for client,(_,_,source) in offers.items()
                           if self._net_offer_undelivered(connection, client, source)}
        fresh, expired = [], []
        trades = {row['id']:row for row in snapshot['trades'] if row['is_open']}
        for symbol,delta in sorted(plan['pairs'].items()):
            if symbol not in clients:
                continue
            initial = None
            if delta['state'] == 'OPEN':
                initial = plan.get('initial_order_quotes', {}).get(symbol)
                if initial is not None and self.clock() >= utc(initial['valid_until']):
                    continue
            trade = trades.get(delta['trade_id'])
            if trade is None and delta['state'] != 'OPEN':
                continue
            leverage = '1' if trade is None else str(number(str(trade['leverage'])))
            candidate = (actions.index(delta['state']),symbol,delta,leverage)
            original = preceding.get(symbol)
            client = clients[symbol]
            frozen = offers.get(client)
            if frozen is not None:
                order_pin,raw,source = frozen
                order, custody = json.loads(raw), json.loads(source)
                if order_pin != digest(order) or raw != encoded(order) or source != encoded(custody):
                    raise ContractError('live_net_offer_original_bytes_changed')
                if self.clock() >= utc(order['valid_until']):
                    if client not in undelivered:
                        continue
                    frozen = None  # retired under the same client ID when the next offer is retained
                else:
                    original = priced.get(custody.get('pricing_sha256'))
                    if original is None:
                        continue
            if original is not None:
                pin,raw,status = original
                request = json.loads(raw)
                body = {k:v for k,v in request.items() if k!='pricing_sha256'}
                if request['pricing_sha256'] != pin or digest(body) != pin or encoded(request) != raw:
                    raise ContractError('live_net_pricing_original_changed')
                if (request['delta'] == delta and request['leverage'] == leverage
                        and request['targets_sha256'] == plan['targets_sha256']
                        and (initial is None or (request['quote'] == initial and request.get('initial_minimum') is True))
                        and request['validation_basis_sha256'] == plan['validation_basis_sha256']):
                    if status not in (None,'READY'):
                        continue
                    if self.clock() < utc(request['valid_until']):
                        return request
                    if frozen is not None:
                        continue
                    expired.append(candidate)
                    continue
            if frozen is not None:
                continue
            fresh.append(candidate)
        choices = fresh or expired
        if not choices or self.clock() >= utc(plan['valid_until']):
            return None
        _,symbol,delta,leverage = min(choices)
        direction = 'buy' if number(delta['residual_quantity']) > 0 else 'sell'
        initial = (plan['initial_order_quotes'].get(symbol)
                   if delta['state'] == 'OPEN' and 'initial_order_quotes' in plan else None)
        if initial is None:
            quote, originals = self._rule_limit_quote(symbol, direction, batch_book=batch_book)
        else:
            quote, originals = initial, ()
            if quote['pair'] != symbol or quote['side'] != direction:
                raise ContractError('live_net_pricing_original_changed')
        deadline = min(utc(plan['valid_until']),utc(quote['valid_until']))
        body = {field:plan[field] for field in ('run_id','writer_package_sha256','revision_sha256',
                                               'decision_sha256','boundary','targets_sha256')}
        body.update(pair=symbol, delta=delta, quote=quote, leverage=leverage, valid_until=stamp(deadline),
                    validation_basis_sha256=plan['validation_basis_sha256'])
        if 'timed_exit' in plan:
            body['timed_exit'] = plan['timed_exit']
        if delta['state'] == 'OPEN' and 'initial_order_quotes' in plan:
            body['initial_minimum'] = True
        request = dict(body, pricing_sha256=digest(body))
        with self.gate.tx() as connection:
            protected = read_fixed(self.base/'control'/'entry_gate.json',self.owner,50_000)
            if (protected != control or self.clock() >= deadline
                    or not self._pricing_revision_current(connection,plan['run_id'],plan['revision_sha256'])):
                raise ContractError('live_net_pricing_original_changed')
            self._retain_rule_limit_originals(originals)
            if self.clock() >= deadline:  # retaining the originals can cross the deadline (#1167)
                raise ContractError('live_net_pricing_original_changed')
            self.require_decision_endorsed(loaded, plan, connection, deadline=deadline)
            connection.execute('INSERT INTO live_rule_pricing_requests VALUES (?,?,?,?,?,?)',
                               (*key,symbol,request['pricing_sha256'],encoded(request)))
        return request

    def verify_rule_net_pricing(self, control, loaded, request):
        """Read the original Worker geometry and verify it against the retained public limit."""
        from executor.freqtrade_supervisor import _USD_M_METADATA_MAX_BYTES
        from executor.position_policy import replay_live_limit_lot

        state = self.base/'state'
        heartbeat = read_fixed(state/'guardian_heartbeat.json',self.uid,50_000)
        now = self.clock()
        if (heartbeat['run_id'] != loaded['run_id']
                or heartbeat['process_start_ticks'] != loaded['process_start_ticks']
                or not timedelta(0) <= now - utc(heartbeat['at']) <= timedelta(seconds=20)
                or not now < utc(request['valid_until'])):
            return None
        inputs = heartbeat.get('live_rule_inputs') or {}
        if request.get('timed_exit') is not None:
            receipt = inputs.get('native_timed_target_pricing') or {}
            current = inputs.get('revision_sha256') == request['revision_sha256']
        else:
            decision = inputs.get('decision') or {}
            receipt = decision.get('native_target_pricing') or {}
            current = decision.get('decision_sha256') == request['decision_sha256']
        if not receipt.get('quantity_sha256') or not current:
            return None
        raw = read_fixed_bytes(state/'live_rule_priced_target.json',self.uid,LIVE_SOURCE_BYTES)
        proof = json.loads(raw)
        if (proof.get('pricing_sha256') != request['pricing_sha256']
                or proof.get('quantity_sha256') != receipt.get('quantity_sha256')):
            return None  # The Worker may still be completing or overwriting a different observation.
        scope = {key: request[key] for key in ('run_id','revision_sha256','decision_sha256','pricing_sha256')}
        scope['process_start_ticks'] = loaded['process_start_ticks']
        if request.get('initial_minimum') is True:
            stop = proof.get('initial_stoploss')
            if type(stop) is not str or not -1 < number(stop) < 0:
                raise ContractError('live_net_pricing_initial_stoploss_changed')
            scope['initial_stoploss'] = stop
        lot = proof['quantity']
        pin = current = proof['quantity_sha256']
        quote, delta = request['quote'], request['delta']
        try:
            disposition = replay_live_limit_lot(lot,delta,quote,request['leverage'],
                                               initial_minimum=request.get('initial_minimum') is True)
        except (KeyError, ValueError, TypeError, ArithmeticError) as error:
            raise ContractError('live_net_pricing_quantity_changed') from error
        if (proof != dict(scope, quantity=lot, quantity_sha256=pin) or raw != encoded(proof).encode()
                or pin != digest(dict(scope, quantity=lot)) or disposition != receipt['state']):
            raise ContractError('live_net_pricing_quantity_changed')
        if (request.get('initial_minimum') is True and disposition == 'READY'
                and number(lot['amount']) != number(lot['minimum_amount'])):
            raise ContractError('live_net_pricing_initial_minimum_changed')
        for source_pin in (quote['source_sha256'], quote['metadata_sha256']):
            if not re.fullmatch(r'[0-9a-f]{64}',source_pin):
                raise ContractError('live_net_offer_market_source')
            path = Path(self.consumer.directory)/'live_sources'/(source_pin+'.limit-market.json')
            if sha256(read_fixed_bytes(path,self.owner,_USD_M_METADATA_MAX_BYTES)) != source_pin:
                raise ContractError('live_net_offer_market_source')
        with self.gate.tx() as connection:
            protected = read_fixed(self.base/'control'/'entry_gate.json',self.owner,50_000)
            if (protected != control or self.clock() >= utc(request['valid_until'])
                    or not self._pricing_revision_current(connection,request['run_id'],request['revision_sha256'])):
                return None
            key = (self.gate.scope,request['run_id'],request['pricing_sha256'])
            frozen = connection.execute('''SELECT body FROM live_rule_pricing_requests
                WHERE scope=? AND run_id=? AND pricing_sha256=?''',key).fetchone()
            if frozen != (encoded(request),):
                raise ContractError('live_net_pricing_original_changed')
            self.require_decision_endorsed(loaded, request, connection, priced=(disposition, pin))
            connection.execute('INSERT OR IGNORE INTO live_rule_pricing_results VALUES (?,?,?,?,?)',(*key,disposition,raw))
            stored_state, archived = connection.execute('''SELECT state,body FROM live_rule_pricing_results
                WHERE scope=? AND run_id=? AND pricing_sha256=?''',key).fetchone()
            retained = json.loads(archived)
            pin = retained.pop('quantity_sha256')
            expected = dict(scope, quantity=lot, process_start_ticks=retained['process_start_ticks'])
            if (stored_state != disposition or retained != expected or digest(retained) != pin
                    or encoded(dict(retained,quantity_sha256=pin)).encode() != archived):
                raise ContractError('live_net_pricing_quantity_changed')
        # quantity_sha256 names the archived original; endorsed_quantity_sha256 is the same lot as the
        # current Worker generation reports it, for the offer and first publication checks (#1331).
        return {'state':'SDK_QUANTITY_VERIFIED' if disposition=='READY' else disposition,'quantity_sha256':pin,
                'endorsed_quantity_sha256':current}

    def retain_rule_net_order(self, snapshot, control, plan, symbol, *, exchange, quote, leverage, stoploss,
                              entry=None, market_metadata=None, priced=None, entry_sources=None, timed_loaded=None,
                              endorsed_quantity=None):
        """Freeze one exact native lot and its Root evidence in the account book."""
        from executor.account_native_client import check_entry_control
        from executor.account_native_root import connect_ro
        from executor.live_net_targets import target_order_offer
        from executor.position_policy import live_net_order_quantity

        now = self.clock()
        check_entry_control(self.record, control, now=now)
        delta = plan['pairs'][symbol]
        if delta['state'] not in ('OPEN', 'ADD', 'REDUCE', 'CLOSE'):
            return None
        if (control['reconciliation'] != 'PASS' or control.get('live_rule_revision_sha256') != plan['revision_sha256']
                or any(control.get(key) for key in ('live_retirement', 'live_retirement_hold', 'live_retirement_error'))
                or (delta['state'] in ('OPEN', 'ADD') and not control['new_entries_allowed'])
                or not plan['native_snapshot_sha256'] == snapshot['snapshot_sha256'] == control['snapshot_sha256']
                or plan['venue_source_sha256'] != self.venue_source_sha256
                or control['live_venue']['source_sha256'] != self.venue_source_sha256):
            raise ContractError('live_net_offer_original_account_changed')
        trades = [t for t in snapshot['trades'] if t['is_open'] and t['pair'] == symbol]
        identity = None
        if delta['trade_id'] is not None:
            if len(trades) != 1 or trades[0]['id'] != delta['trade_id']:
                raise ContractError('live_net_offer_original_trade_changed')
            trade, = trades
            side = 'sell' if trade['is_short'] else 'buy'
            entries = [o for o in snapshot['orders'] if o['ft_trade_id'] == trade['id'] and o['ft_order_side'] == side]
            if not entries:
                raise ContractError('live_net_offer_original_trade_changed')
            identity = native_target_trade_identity(trade, min(entries, key=lambda row: row['id']))
        elif trades:
            raise ContractError('live_net_offer_original_trade_changed')

        expected_side = 'buy' if number(delta['residual_quantity']) > 0 else 'sell'
        originals = ()
        initial = None
        initial_stop = None
        if delta['state'] == 'OPEN':
            initial = plan.get('initial_order_quotes', {}).get(symbol)
            if initial is not None:
                if quote is not None and quote != initial:
                    raise ContractError('live_net_offer_initial_quote_changed')
                quote = initial
        if quote is None:
            quote, originals = self._rule_limit_quote(symbol, expected_side, market_metadata)
            now = self.clock()
        if (quote.get('pair') != symbol or quote.get('side') != expected_side
                or not re.fullmatch(r'[0-9a-f]{64}', quote.get('source_sha256') or '')
                or not timedelta(0) <= now - utc(quote['observed_at']) <= timedelta(seconds=20)):
            raise ContractError('live_net_offer_market_source')
        if priced is None:
            lot = live_net_order_quantity(exchange, symbol, delta, ordertype=quote['order_type'], rate=quote['rate'],
                                          leverage=leverage, stoploss=stoploss, market_mark=quote.get('market_mark'),
                                          initial_minimum='initial_order_quotes' in plan)
        else:
            request, quantity_pin = priced
            if (request['pair'] != symbol or request['delta'] != delta or request['quote'] != quote
                    or request['leverage'] != leverage
                    or (request.get('initial_minimum') is True) != (
                        delta['state'] == 'OPEN' and 'initial_order_quotes' in plan)
                    or any(request[k] != plan[k] for k in ('run_id','revision_sha256','decision_sha256',
                                                            'targets_sha256','validation_basis_sha256'))):
                raise ContractError('live_net_offer_pricing_changed')
            with self.consumer.connect() as connection:
                stored = connection.execute('''SELECT r.body,v.body FROM live_rule_pricing_requests r
                    JOIN live_rule_pricing_results v USING (scope,run_id,pricing_sha256)
                    WHERE r.scope=? AND r.run_id=? AND r.pricing_sha256=? AND v.state='READY' ''',
                    (self.gate.scope,plan['run_id'],request['pricing_sha256'])).fetchone()
            if not stored or stored[0] != encoded(request):
                raise ContractError('live_net_offer_pricing_changed')
            proof = json.loads(stored[1])
            pin = proof.pop('quantity_sha256')
            if pin != quantity_pin or pin != digest(proof) or proof['pricing_sha256'] != request['pricing_sha256']:
                raise ContractError('live_net_offer_pricing_changed')
            initial_stop = proof.get('initial_stoploss')
            lot = proof['quantity']
            from executor.position_policy import replay_live_limit_lot
            replay_live_limit_lot(lot,delta,quote,leverage,initial_minimum=request.get('initial_minimum') is True)
        if lot['state'] != 'READY':
            return {'state': lot['state'], 'decision_sha256': plan['decision_sha256'], 'lot': lot}
        if (delta['state'] == 'OPEN' and 'initial_order_quotes' in plan
                and number(lot['amount']) != number(lot['minimum_amount'])):
            raise ContractError('live_net_pricing_initial_minimum_changed')
        deadline = min(utc(quote['valid_until']), utc(quote['observed_at']) + timedelta(seconds=20))
        if priced is not None:
            deadline = min(deadline,utc(request['valid_until']))
        if entry_sources is not None:
            deadline = min(deadline,*(utc(item['received_at'])+timedelta(seconds=20) for item in entry_sources.values()))
        offer = target_order_offer(plan, symbol, lot, trade=identity, rate=quote['rate'],
                                   leverage=leverage, quote_until=stamp(deadline), now=now)
        with self.gate.tx() as connection:
            now = self.clock()
            check_entry_control(self.record, control, now=now)
            protected = read_fixed(self.base / 'control' / 'entry_gate.json', self.owner, 50_000)
            if protected != control or now >= utc(offer['valid_until']):
                raise ContractError('live_net_offer_original_account_changed')
            timed = plan.get('timed_exit')
            if timed is not None:
                if not priced or not timed_loaded or request.get('timed_exit') != timed or not offer['reduce_only']:
                    raise ContractError('live_timed_offer_unbound')
                if self._timed_rule_plan(connection,snapshot,control,timed_loaded,pair_name=symbol) != plan:
                    raise ContractError('live_timed_offer_original_changed')
            else:
                pin = connection.execute('''SELECT p.revision_sha256,t.targets_sha256,t.body
                    FROM live_rule_net_targets t JOIN live_rule_publications p
                    ON t.scope=p.scope AND t.run_id=p.run_id AND t.revision=p.revision
                    WHERE p.scope=? AND p.run_id=? AND p.revision=(SELECT MAX(revision)
                        FROM live_rule_publications WHERE scope=p.scope AND run_id=p.run_id)
                    ORDER BY t.boundary DESC LIMIT 1''', (self.gate.scope, offer['run_id'])).fetchone()
                if not pin or pin[:2] != (offer['revision_sha256'], offer['targets_sha256']):
                    raise ContractError('live_net_offer_decision_changed')
                targets = json.loads(pin[2])
                payload = {key: value for key, value in targets.items() if key != 'targets_sha256'}
                if (pin[2] != encoded(targets) or targets['targets_sha256'] != pin[1] or digest(payload) != pin[1]
                        or targets['decision_sha256'] != offer['decision_sha256']
                        or targets.get('validation_basis_sha256') != plan.get('validation_basis_sha256')):
                    raise ContractError('live_net_offer_decision_changed')
            approved_client = offer['client_order_id'] if (control.get('live_target_order') or {}).get(
                'client_order_id') == offer['client_order_id'] else None
            with closing(connect_ro(self.base / 'state' / 'entry_attempts.sqlite3', self.uid)) as worker:
                worker.execute('BEGIN')
                wire_pending = worker.execute('''SELECT 1 FROM live_wire_v1 WHERE json_extract(body,'$.symbol')=?
                    AND state IN ('PREPARED','SUBMITTING','UNKNOWN','RETURNED') LIMIT 1''', (symbol,)).fetchone()
                local_pending = worker.execute('''SELECT client_id,phase,body FROM account_native_requests
                    WHERE json_extract(body,'$.pair')=? AND phase IN ('REQUESTED','ARMED','CREATE_ATTEMPTED','UNKNOWN')''',
                    (symbol,)).fetchall()
                if wire_pending or any(client != approved_client or phase not in ('REQUESTED','ARMED')
                    or (json.loads(body).get('position_plan') or {}).get('live_target_order') != control.get('live_target_order')
                    for client, phase, body in local_pending):
                    raise ContractError('live_net_offer_original_request_pending')
                if identity is not None:
                    birth = min(entries, key=lambda row: row['id'])
                    proof = self._target_entry_leg({'record': self.record}, trade, identity['entry_order_id'],
                        number(str(birth['amount'])), connection, worker)
                    if proof['state'] != 'ADOPTED' or proof['seed']['live_target_order']['action'] != 'OPEN':
                        raise ContractError('live_net_offer_original_trade_changed')
            held = connection.execute('''SELECT client_order_id,state FROM account_gate_intents
                WHERE scope=? AND json_extract(body,'$.pair')=? AND state IN ('RESERVED','SUBMITTING','UNKNOWN')''',
                (self.gate.scope, symbol)).fetchall()
            if any(client != approved_client or phase == 'UNKNOWN' for client, phase in held):
                raise ContractError('live_net_offer_original_request_pending')
            if timed is None:
                managed = {identity['id']} if identity is not None else set()
                proved, effective, timed_limits = self._reconcile_rule_decision(
                    connection, targets, snapshot, managed, (), now, timed_loaded, retain=False)
                if proved.get(symbol) != delta:
                    raise ContractError('live_net_offer_reconciled_delta_changed')
            connection.execute('''CREATE TABLE IF NOT EXISTS live_rule_net_order_offers (
                scope TEXT NOT NULL, client_id TEXT NOT NULL, order_sha256 TEXT NOT NULL,
                body TEXT NOT NULL, source TEXT NOT NULL, PRIMARY KEY(scope,client_id))''')
            for statement in _NET_ORDER_PUBLICATION_TABLES:
                connection.execute(statement)
            old = connection.execute('SELECT order_sha256,body,source FROM live_rule_net_order_offers WHERE scope=? AND client_id=?',
                                     (self.gate.scope, offer['client_order_id'])).fetchone()
            if old:
                frozen = json.loads(old[1])
                source = json.loads(old[2])
                if old[:2] != (digest(frozen), encoded(frozen)) or old[2] != encoded(source):
                    raise ContractError('live_net_offer_original_bytes_changed')
                if (priced is not None and not now < utc(frozen['valid_until'])
                        and self._net_offer_undelivered(connection, offer['client_order_id'], old[2])):
                    # Expired before any copy could leave Root (#1331): keep the original bytes in an
                    # append-only table and let this window price it again under the same client ID.
                    connection.execute('''CREATE TABLE IF NOT EXISTS live_rule_net_order_offers_retired (
                        scope TEXT NOT NULL, client_id TEXT NOT NULL, order_sha256 TEXT NOT NULL,
                        body TEXT NOT NULL, source TEXT NOT NULL, retired_at TEXT NOT NULL,
                        PRIMARY KEY(scope,client_id,order_sha256))''')
                    connection.execute('INSERT INTO live_rule_net_order_offers_retired VALUES (?,?,?,?,?,?)',
                                       (self.gate.scope, offer['client_order_id'], *old, stamp(now)))
                    connection.execute('''DELETE FROM live_rule_net_order_offers
                        WHERE scope=? AND client_id=? AND order_sha256=?''',
                        (self.gate.scope, offer['client_order_id'], old[0]))
                    old = None
            if old:
                if priced is not None and source.get('pricing_sha256') != request['pricing_sha256']:
                    return {'state': 'WAIT_ORIGINAL_NET_OFFER', 'client_order_id': offer['client_order_id']}
                # With the same original client ID a later quote can invalidate
                # the proposal, but cannot silently price it as a new order.
                if frozen != dict(offer, valid_until=frozen['valid_until']) or not now < utc(frozen['valid_until']) <= deadline:
                    return {'state': 'WAIT_ORIGINAL_NET_OFFER', 'client_order_id': offer['client_order_id']}
                return {'state': 'READY', 'order': frozen, 'entry': source['entry']}
            if priced is not None and not offer['reduce_only']:
                if entry_sources is None:
                    raise ContractError('live_net_entry_risk_source_missing')
                if offer['action']=='OPEN':
                    entry = self._priced_open_entry(connection,plan,offer,quote,entry_sources,now,initial_stop)
                else:
                    fee = self._check_target_account_fee(offer,entry_sources['commission'],now=now)['fee_rate']
                    risk,_,_ = self._signed_add_risk(offer,trade,entry_sources['bracket'],fee,now)
                    entry = self._priced_entry_plan(plan,offer,fee,{key:risk[key] for key in
                                                                  ('stop_price','liquidation_price')})
            # Insert the offer itself in the trusted risk plan, never in a
            # worker-supplied pre-existing nested order.
            if entry is not None:
                entry = dict(entry, position_plan=dict(entry['position_plan'], live_target_order=offer))
                if offer['action'] == 'OPEN' and 'initial_order_quotes' in plan:
                    entry['position_plan']['live_initial_minimum'] = True
            source = {'net_plan': plan, 'quantity': lot, 'quote': quote, 'entry': entry}
            if not offer['reduce_only']:
                inventory = None
                if timed_loaded and timed_loaded.get('live_rule_timed_exit_v1') is True:
                    inventory = self._entry_inventory(connection,snapshot,offer,timed_limits.get(symbol,{}))
                basis = self._entry_attribution_basis(connection,offer,targets,inventory=inventory)
                if basis is not None:
                    source['entry_attribution_basis'] = basis
                    if inventory is not None:
                        source['entry_inventory'] = inventory
            elif timed_loaded and timed_loaded.get('live_rule_timed_exit_v1') is True:
                if timed is not None:
                    lots = plan['exit_lots']
                else:
                    from executor.live_timed_exit import ordinary_sale_lots

                    records = self._rule_entry_records(connection,snapshot,{symbol})
                    owned = self._owned_rule_lots(connection,snapshot,symbol,offer['trade_id'],records)
                    desired = {p: cells[symbol] for p,cells in effective['contributions'].items() if symbol in cells}
                    lots = ordinary_sale_lots(owned,desired,offer) if owned else None
                if lots:
                    source['exit_attribution_basis'] = dict(order_sha256=digest(offer),lots_sha256=digest(lots),lots=lots)
            if priced is not None:
                source.update(pricing_sha256=request['pricing_sha256'], quantity_sha256=quantity_pin,
                              delivery_ledger=_NET_OFFER_PUBLISHER)
            if entry_sources is not None:
                source['entry_sources'] = entry_sources
            directory = Path(self.consumer.directory) / 'live_sources'
            account_pin = self.venue_source_sha256
            if not re.fullmatch(r'[0-9a-f]{64}', account_pin or ''):
                raise ContractError('live_net_offer_original_account_changed')
            account_file = directory / (account_pin + '.json')
            if not account_file.exists():
                original = read_fixed_bytes(directory / 'LATEST.json', self.owner, LIVE_SOURCE_BYTES)
                if sha256(original) != account_pin:
                    raise ContractError('live_net_offer_original_account_changed')
                atomic_bytes(account_file, original, maximum=LIVE_SOURCE_BYTES)
            if sha256(read_fixed_bytes(account_file, self.owner, LIVE_SOURCE_BYTES)) != account_pin:
                raise ContractError('live_net_offer_original_account_changed')
            if originals:
                source['limit_market_originals'] = self._retain_rule_limit_originals(originals)
            if priced is not None and timed_loaded is not None:  # an offer from an ordinary pricing request
                self.require_decision_endorsed(timed_loaded, plan, connection, deadline=utc(offer['valid_until']),
                                               priced=('READY', endorsed_quantity or quantity_pin))
            connection.execute('INSERT INTO live_rule_net_order_offers VALUES (?,?,?,?,?)',
                (self.gate.scope, offer['client_order_id'], digest(offer), encoded(offer), encoded(source)))
        return {'state': 'READY', 'order': offer, 'entry': entry}

    @staticmethod
    def _signed_entry_bracket(source, now):
        from executor.live_venue_v1 import decode_live_json

        raw = b64decode(source['body_base64'],validate=True)
        if (source['endpoint'] != '/fapi/v1/leverageBracket' or len(raw) != source['bytes']
                or sha256(raw) != source['sha256']
                or not timedelta(0) <= now-utc(source['received_at']) <= timedelta(seconds=20)):
            raise ContractError('live_net_entry_bracket_source')
        value = decode_live_json(raw,parse_float=Decimal)
        if type(value) is list:
            value, = value
        return value

    def _priced_open_entry(self, connection, plan, offer, quote, sources, now, initial_stop=None):
        from executor.position_policy import MINIMUM_ENTRY_SIZING, live_target_open_risk

        if (self.cfg.get('entry_sizing') != MINIMUM_ENTRY_SIZING
                or self.record.get('execution_commission_read') is not None or not is_dynamic(self.cfg)):
            raise ContractError('live_net_open_risk_scope')
        validation_pin = plan['validation_basis_sha256']
        original, = connection.execute('''SELECT body FROM live_rule_validation_inputs
            WHERE scope=? AND run_id=? AND validation_sha256=?''',
            (self.gate.scope,plan['run_id'],validation_pin)).fetchone()
        proof = json.loads(original)
        if proof.pop('validation_sha256') != validation_pin or digest(proof) != validation_pin:
            raise ContractError('live_net_worker_validation_original_changed')
        stop = proof['pairs'].get(offer['pair'], {}).get('stoploss')
        if initial_stop is not None:
            if not -1 < number(initial_stop) < 0 or (stop is not None and number(stop) != number(initial_stop)):
                raise ContractError('live_net_pricing_initial_stoploss_changed')
            stop = initial_stop
        if stop is None:
            raise ContractError('live_net_open_risk_scope')
        fee = self._check_target_account_fee(offer,sources['commission'],now=now)['fee_rate']
        risk = live_target_open_risk(offer,bracket=self._signed_entry_bracket(sources['bracket'],now),
                                    stoploss=stop,
                                    price_tick=quote['market']['price_tick'],fee_rate=fee)
        return self._priced_entry_plan(plan,offer,fee,risk)

    def _priced_entry_plan(self, plan, offer, fee, risk):
        from executor.position_policy import MINIMUM_ENTRY_SIZING

        notional = number(offer['amount'])*number(offer['rate'])
        position = dict(risk,side='long' if offer['side']=='buy' else 'short',
                        amount=offer['amount'],price=offer['rate'],notional=str(notional),
                        margin=str(notional/number(offer['leverage'])),
                        leverage=offer['leverage'],policy=self.gate.policy,entry_sizing=MINIMUM_ENTRY_SIZING,
                        original_allocation_notional=str(notional),source_sha256=plan['venue_source_sha256'],
                        observed_at=self.venue['observed_at'])
        return {'position_plan':position,'order_plan':dict(amount=offer['amount'],price=offer['rate'],
                notional=str(notional),fee_rate=fee,ordertype='limit')}

    def offer_priced_rule_net_order(self, snapshot, control, loaded, request, result):
        """Build a protected offer using original pricing and current signed risk evidence."""
        if (control.get('live_rule_execution') != 'SIGNED_NET_TARGET_V1'
                or (result or {}).get('state') != 'SDK_QUANTITY_VERIFIED'
                or not self.clock() < utc(request['valid_until'])):
            return None
        action = request['delta']['state']
        sources = None
        if action in ('OPEN','ADD'):
            if (not control['new_entries_allowed'] or not self.enabled()
                    or not is_dynamic(self.cfg) or self.cfg.get('entry_sizing') != 'VENUE_MINIMUM'
                    or self.record.get('execution_commission_read') is not None):
                return None
            reader = self.reader_factory(self.cfg['credentials_file'],credential_identity=self.cfg['credentials_identity'])
            symbol = request['pair'].split('/')[0]+'USDT'
            fee = reader.commission(symbol,timeout=3)
            commission, = fee['sources']
            reader.read('/fapi/v1/leverageBracket',{'symbol':symbol},timeout=3)
            sources = {'commission':commission,'bracket':reader.sources[-1]}
        if request.get('timed_exit') is not None:
            with self.consumer.connect() as connection:
                plan = self._timed_rule_plan(connection,snapshot,control,loaded,pair_name=request['pair'])
            if plan is None:
                return None
        else:
            plan = self.prepare_rule_net_targets(snapshot,control,loaded)
        return self.retain_rule_net_order(snapshot,control,plan,request['pair'],exchange=None,
            quote=request['quote'],leverage=request['leverage'],stoploss=None,
            priced=(request,result['quantity_sha256']),entry_sources=sources,timed_loaded=loaded,
            endorsed_quantity=result.get('endorsed_quantity_sha256'))

    def project_rule_net_order(self, snapshot, control, proposal):
        """One protected publication (or withdrawal) of a durable exact order."""
        from executor.account_native_client import net_entry_deadline

        projected = dict(control, live_rule_execution='SIGNED_NET_TARGET_V1')
        projected.pop('live_target_order', None)
        projected.pop('live_target_entry', None)
        now = self.clock()
        order = proposal.get('live_target_order')
        if (not order or control.get('live_rule_revision_sha256') != order['revision_sha256']
                or control['reconciliation'] != 'PASS' or not self.reconciled
                or any(control.get(key) for key in ('live_retirement', 'live_retirement_hold', 'live_retirement_error'))
                or (not order['reduce_only'] and not control['new_entries_allowed'])
                or not utc(order['signal_at']) <= now < utc(order['valid_until'])
                or order['run_id'] != self.record['run_id'] or order['writer_package_sha256'] != self.record['package_sha256']
                or snapshot['snapshot_sha256'] != control['snapshot_sha256']
                or control['live_venue']['source_sha256'] != self.venue_source_sha256
                or number(self.venue['quantities'].get(order['pair'], '0')) != number(order['position_quantity'])
                or any(pair(o['symbol']) == order['pair'] for o in self.venue['open_orders'])):
            return projected
        with self.consumer.connect() as connection:
            if not self._pricing_revision_current(connection,order['run_id'],order['revision_sha256']):
                return projected
            stored = connection.execute('''SELECT order_sha256,body,source FROM live_rule_net_order_offers
                WHERE scope=? AND client_id=?''', (self.gate.scope, order['client_order_id'])).fetchone()
        if not stored or stored[:2] != (digest(order), encoded(order)):
            raise ContractError('live_net_offer_original_bytes_changed')
        entry = json.loads(stored[2])['entry']
        if not order['reduce_only']:
            if (entry is None or entry != proposal.get('live_target_entry')
                    or now >= net_entry_deadline(self.record,projected,self.base/'control/entry_gate.json',self.owner)):
                return projected
            projected['live_target_entry'] = entry
        projected['live_target_order'] = order
        return projected

    def _current_target_request(self, request):
        """Identify a request for an already published order before signed reads."""
        try:
            intent = request['intent']
            order = intent['position_plan']['live_target_order']
            control = read_fixed(self.base / 'control' / 'entry_gate.json', self.owner, 50_000)
            entry = control.get('live_target_entry') or {}
            if (order['action'] not in ('OPEN', 'ADD') or order != control.get('live_target_order')
                    or order['client_order_id'] != intent['client_order_id']
                    or order['pair'] != intent['pair'] or order['pair'] not in self.record['pairs']
                    or order['run_id'] != self.record['run_id']
                    or order['writer_package_sha256'] != self.record['package_sha256']
                    or control.get('live_rule_execution') != 'SIGNED_NET_TARGET_V1'
                    or control.get('new_entries_allowed') is not True
                    or any(entry.get(k) != intent.get(k) for k in ('position_plan', 'order_plan', 'commission_quote'))
                    or order['revision_sha256'] != control.get('live_rule_revision_sha256')
                    or not max(utc(order['signal_at']), utc(control['observed_at'])) <= self.clock()
                    < min(utc(order['valid_until']), utc(control['valid_until']))):
                return None
            return order
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def _target_entry_bracket(self, reader, order):
        if order is None:
            return None
        try:
            symbol = order['pair'].split('/')[0] + 'USDT'
            bracket = reader.read('/fapi/v1/leverageBracket', {'symbol': symbol}, timeout=3)
            if type(bracket) is list and len(bracket) == 1:
                bracket = bracket[0]
            return order['client_order_id'], bracket, reader.sources[-1]
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def _target_account_fee(self, reader, order):
        """Capture the original fee for an unregistered net-target entry."""
        if order is None or self.record.get('execution_commission_read') is not None:
            return None
        try:
            fees = reader.commission(order['pair'].split('/')[0] + 'USDT', timeout=3)
            source, = fees['sources']
            return self._check_target_account_fee(order, source, now=self.clock())
        except (OSError, ValueError, KeyError, TypeError, ArithmeticError):
            return None

    @staticmethod
    def _check_target_account_fee(order, source, *, now):
        if (source['endpoint'] != '/fapi/v1/commissionRate'
                or not timedelta(0) <= now - utc(source['received_at']) <= timedelta(seconds=20)):
            raise ContractError('live_net_account_fee_source')
        raw = b64decode(source['body_base64'], validate=True)
        if len(raw) != source['bytes'] or sha256(raw) != source['sha256']:
            raise ContractError('live_net_account_fee_source')
        value = strict_json(raw)
        if value['symbol'] != order['pair'].split('/')[0] + 'USDT':
            raise ContractError('live_net_account_fee_source')
        maker = number(value['makerCommissionRate'])
        taker = number(value['takerCommissionRate'])
        if not -1 <= maker <= 1 or not -1 <= taker <= 1:
            raise ContractError('live_net_account_fee_source')
        return {'client_order_id': order['client_order_id'], 'fee_rate': str(max(Decimal(0), maker, taker)),
                'source': source}

    def _target_order_check(self, connection, record, body, observation, now):
        """Recheck the original offer, current signed holding and combined risk."""
        from executor.account_native_client import check_entry_control, net_entry_deadline
        from executor.account_native_root import connect_ro

        order = body['position_plan']['live_target_order']
        client = body['client_order_id']
        current = self._current_entry_control
        protected = read_fixed(self.base / 'control' / 'entry_gate.json', self.owner, 50_000)
        check_entry_control(record, protected, now=now)
        if (protected.get('live_rule_execution') != 'SIGNED_NET_TARGET_V1'
                or protected.get('live_target_order') != order or not protected['new_entries_allowed']
                or not current['new_entries_allowed'] or current['reconciliation'] != 'PASS'
                or any(protected.get(k) for k in ('live_retirement', 'live_retirement_hold', 'live_retirement_error'))
                or not utc(order['signal_at']) <= now < utc(order['valid_until'])
                or not now < net_entry_deadline(record,protected,self.base/'control/entry_gate.json',self.owner)
                or not now < net_entry_deadline(record,current,self.base/'control/entry_gate.json',self.owner)
                or current.get('live_rule_revision_sha256') != protected.get('live_rule_revision_sha256')
                or protected.get('live_rule_revision_sha256') != order['revision_sha256']
                or self.venue_source_sha256 != observation['source_sha256']
                or not self.reconciled):
            raise ContractError('live_net_protected_offer_changed')
        pin = connection.execute('''SELECT revision_sha256 FROM live_rule_publications
            WHERE scope=? AND run_id=? ORDER BY revision DESC LIMIT 1''', (self.gate.scope, order['run_id'])).fetchone()
        frozen = connection.execute('''SELECT order_sha256,body,source FROM live_rule_net_order_offers
            WHERE scope=? AND client_id=?''', (self.gate.scope, client)).fetchone()
        if (pin != (order['revision_sha256'],) or not frozen or frozen[:2] != (digest(order), encoded(order))):
            raise ContractError('live_net_protected_offer_changed')
        entry = json.loads(frozen[2])['entry']
        if not entry or entry != protected.get('live_target_entry') or any(
                entry.get(field) != body.get(field) for field in ('position_plan', 'order_plan', 'commission_quote')):
            raise ContractError('live_net_protected_offer_changed')
        proof = {'target_order': order, 'source_sha256': observation['source_sha256']}
        if record.get('execution_commission_read') is None:
            account_fee = self._target_fee
            if account_fee is None or now - utc(account_fee['source']['received_at']) > timedelta(seconds=20):
                raise LiveTargetAccountFeeUnavailable('live_net_account_fee_unavailable')
            if (account_fee != self._check_target_account_fee(order, account_fee['source'], now=now)
                    or number(body['fee_rate']) < number(account_fee['fee_rate'])):
                raise ContractError('live_net_account_fee_changed')
            proof['account_commission_sha256'] = account_fee['source']['sha256']
            original = {'scope': self.gate.scope, 'account_source_sha256': observation['source_sha256'],
                        'commission': account_fee}
            raw = encoded(original).encode()
            self._retain_commission_original(connection, sha256(raw), raw)
            proof['account_commission_original_sha256'] = sha256(raw)
        elif not body.get('commission_quote'):
            raise ContractError('live_net_account_fee_changed')

        snapshot, venue = self._target_snapshot, self.venue
        checked = current['live_venue']['reconciliation']
        if order['action'] == 'OPEN':
            if (order['target_trade'] is not None or order['trade_id'] is not None or number(order['position_quantity']) != 0
                    or number(venue['quantities'].get(order['pair'], '0')) != 0
                    or any(t['pair'] == order['pair'] and t['is_open'] for t in snapshot['trades'])
                    or any(pair(o['symbol']) == order['pair'] for o in venue['open_orders'])):
                raise ContractError('live_net_protected_offer_changed')
            source = json.loads(frozen[2])
            if 'pricing_sha256' in source:
                from executor.position_policy import live_target_open_risk

                if self._target_bracket is None or self._target_bracket[0] != client:
                    raise LiveTargetOpenRiskUnavailable('live_net_open_bracket_unavailable')
                bracket_receipt = self._target_bracket[2]
                actual = live_target_open_risk(order,bracket=self._signed_entry_bracket(bracket_receipt,now),
                    stoploss=entry['position_plan']['stoploss'],price_tick=source['quote']['market']['price_tick'],
                    fee_rate=body['fee_rate'])
                if any(entry['position_plan'].get(field) != val for field,val in actual.items()):
                    raise ContractError('live_net_open_risk_changed')
                proof['open_bracket_sha256'] = bracket_receipt['sha256']
            return proof
        held_trade = self._held_target_add_trade(snapshot, venue, checked, body, order)
        if held_trade is None or self._target_bracket is None:
            raise ContractError('live_net_add_combined_risk_unavailable')
        trade, birth, identity, holding = held_trade
        name = order['pair']
        if (identity != order['target_trade'] or holding != number(order['position_quantity'])
                or holding != number(checked['expected_quantities'][name])
                or any(pair(o['symbol']) == name for o in venue['open_orders'])
                or any(o['ft_trade_id'] == trade['id'] and o['ft_is_open'] for o in snapshot['orders'])):
            raise ContractError('live_net_add_original_holding_changed')
        bracket_client, _, bracket_receipt = self._target_bracket
        if (bracket_client != client
                or number(body['position_plan']['stop_price']) != number(str(trade['stop_loss']))):
            raise ContractError('live_net_add_signed_risk_basis_changed')
        risk, position_receipt, config_receipt = self._signed_add_risk(order,trade,bracket_receipt,body['fee_rate'],now)

        legs = []
        with closing(connect_ro(self.base / 'state' / 'entry_attempts.sqlite3', self.uid)) as worker:
            worker.execute('BEGIN')
            for leg in snapshot['orders']:
                if leg['ft_trade_id'] != trade['id'] or leg['ft_order_side'] != order['side'] or not number(str(leg.get('filled') or 0)):
                    continue
                leg_proof = self._target_entry_leg({'record': record}, trade, str(leg['order_id']),
                                                  number(str(leg['amount'])), connection, worker)
                if (leg_proof['state'] != 'ADOPTED'
                        or (leg['id'] != birth['id'] and leg_proof['seed'].get('target_trade') != identity)):
                    raise ContractError('live_net_add_original_holding_changed')
                legs.append(leg_proof['request']['intent_id'])
        detail = {'order_sha256': digest(order), 'native_snapshot_sha256': snapshot['snapshot_sha256'],
                  'position_sha256': position_receipt['sha256'], 'bracket_sha256': bracket_receipt['sha256'],
                  'symbol_config_sha256': config_receipt['sha256'], 'risk': risk,
                  'position_intent_ids': sorted(legs)}
        if 'account_commission_sha256' in proof:
            detail['account_commission_sha256'] = proof['account_commission_sha256']
            detail['account_commission_original_sha256'] = proof['account_commission_original_sha256']
        detail = encoded(detail)
        connection.execute('''CREATE TABLE IF NOT EXISTS live_target_add_risk_checks (
            scope TEXT NOT NULL, client_id TEXT NOT NULL, source_sha256 TEXT NOT NULL, body TEXT NOT NULL,
            PRIMARY KEY(scope,client_id,source_sha256))''')
        key = (self.gate.scope, client, observation['source_sha256'])
        connection.execute('INSERT OR IGNORE INTO live_target_add_risk_checks VALUES (?,?,?,?)', (*key, detail))
        if connection.execute('''SELECT body FROM live_target_add_risk_checks
            WHERE scope=? AND client_id=? AND source_sha256=?''', key).fetchone() != (detail,):
            raise ContractError('live_net_add_risk_receipt_changed')
        return dict(proof, held_quantity=str(holding), held_leverage=order['leverage'],
                    position_intent_ids=legs, combined_risk_pass=True)

    def _signed_add_risk(self, order, trade, bracket_receipt, fee, now):
        from executor.live_venue_v1 import decode_live_json
        from executor.position_policy import live_target_add_risk

        symbol = order['pair'].split('/')[0]+'USDT'
        venue = self.venue
        positions = [p for p in venue['positions'] if p['symbol']==symbol]
        position_receipt, = [s for s in venue['sources'] if s['endpoint']=='/fapi/v3/positionRisk']
        configs = []
        for source in venue['sources']:
            if source['endpoint'] == '/fapi/v1/symbolConfig':
                raw = b64decode(source['body_base64'],validate=True)
                if len(raw) != source['bytes'] or sha256(raw) != source['sha256']:
                    raise ContractError('live_net_add_signed_symbol_changed')
                configs.extend((c,source) for c in decode_live_json(raw,parse_float=Decimal) if c['symbol']==symbol)
        config,config_receipt = configs[0] if len(configs)==1 else ({},{})
        if (len(positions)!=1 or config.get('marginType')!='ISOLATED'
                or config.get('isAutoAddMargin') not in ('false',False)
                or number(str(config['leverage'])) != number(order['leverage'])
                or not all(timedelta(0)<=now-utc(s['received_at'])<=timedelta(seconds=20)
                           for s in (position_receipt,config_receipt))):
            raise ContractError('live_net_add_signed_risk_basis_changed')
        risk = live_target_add_risk(order,position=positions[0],bracket=self._signed_entry_bracket(bracket_receipt,now),
            leverage=order['leverage'],stop_price=str(trade['stop_loss']),fee_rate=fee,
            liquidation_buffer='0',maximum_notional=str(config['maxNotionalValue']))
        return risk,position_receipt,config_receipt

    def enabled(self):
        if self.manage_only:
            return False
        try:
            value=read_fixed(self.cfg['live_switch_file'],self.owner)
            return (value.get('schema_version')==1 and value.get('enabled')is True
                    and value.get('source_commit')==self.cfg['source_commit'])
        except (OSError,ValueError):return False

    def _order(self,reader,native):
        name,oid=native['ft_pair'],str(native['order_id'])
        with self.consumer.connect()as c:
            row=c.execute('SELECT body FROM live_venue_orders_v1 WHERE pair=? AND order_id=?',(name,oid)).fetchone()
        if row:
            prior=json.loads(row[0])
            if prior['complete'] and _distinct_fill_ids(prior.get('fills')):return prior
        symbol=name.split('/')[0]+'USDT';before=len(reader.sources)
        order=reader.read('/fapi/v1/order',{'symbol':symbol,'orderId':oid})
        if type(order)is not dict or str(order.get('orderId'))!=oid or order.get('symbol')!=symbol:
            raise ReadError('live_venue_order_binding')
        fills=reader.read('/fapi/v1/userTrades',{'symbol':symbol,'orderId':oid,'limit':1000})
        if type(fills)is not list or len(fills)>1000:raise ReadError('live_venue_fills_schema')
        if any(str(f.get('orderId'))!=oid or f.get('symbol')!=symbol for f in fills):raise ReadError('live_venue_fill_binding')
        quantity=sum((number(f['qty'])for f in fills),Decimal(0));expected=number(order['executedQty'])
        # Matching the total quantity cannot detect a repeated fill replacing
        # another fill of the same size. Retain the receipt but keep costs pending.
        complete=(order['status']in('FILLED','CANCELED','EXPIRED','EXPIRED_IN_MATCH','REJECTED')
                  and len(fills)<1000 and _distinct_fill_ids(fills)
                  and abs(quantity-expected)<=Decimal('.00000001'))
        result={'order':order,'fills':fills,'complete':complete,'sources':reader.sources[before:]}
        with self.consumer.connect()as c:
            c.execute('INSERT OR REPLACE INTO live_venue_orders_v1 VALUES(?,?,?)',(name,oid,encoded(result)))
        return result

    def _entry_attribution_basis(self, root, offer, targets, *, inventory=None):
        from executor.live_net_targets import entry_attribution_basis

        revision, boundary = targets.get('revision'), targets.get('boundary')
        if type(revision) is not int or boundary != offer['signal_at']:
            return None
        try:
            prior = root.execute('''SELECT targets_sha256,body FROM live_rule_net_targets
                WHERE scope=? AND run_id=? AND (boundary,revision)<(?,?)
                ORDER BY boundary DESC,revision DESC LIMIT 1''',
                (self.gate.scope, offer['run_id'], boundary, revision)).fetchone()
            previous = json.loads(prior[1]) if prior else {}
            if prior and (previous.get('targets_sha256') != prior[0]
                          or prior != (digest({key: value for key, value in previous.items()
                                              if key != 'targets_sha256'}), encoded(previous))):
                return None
            return entry_attribution_basis(offer,targets,previous,inventory=inventory)
        except (ValueError, KeyError, TypeError, ArithmeticError, sqlite3.Error):
            return None

    def _pending_entry_attributions(self):
        """Look up new attributed offers once per observation, before reading the venue."""
        try:
            with self.consumer.connect() as root:
                root.execute('PRAGMA busy_timeout=50')
                tables = {name for name, in root.execute('''SELECT name FROM sqlite_schema WHERE name IN
                    ('live_rule_net_order_offers','live_rule_entry_fills')''')}
                if 'live_rule_net_order_offers' not in tables:
                    return set()
                query = '''SELECT o.client_id FROM live_rule_net_order_offers o
                    WHERE o.scope=? AND json_extract(o.body,'$.run_id')=?
                    AND json_type(o.source,'$.entry_attribution_basis')='object' '''
                if 'live_rule_entry_fills' in tables:
                    query += '''AND NOT EXISTS (SELECT 1 FROM live_rule_entry_fills f
                        WHERE f.scope=o.scope AND f.run_id=json_extract(o.body,'$.run_id') AND f.client_id=o.client_id)'''
                return {client for client, in root.execute(query, (self.gate.scope, self.record['run_id']))}
        except sqlite3.Error:
            return set()

    def _retain_entry_attribution(self, native, trade, receipt):
        """Bind an attributed fill to the existing Root, Worker and venue originals."""
        from executor.account_native_root import connect_ro
        from executor.live_net_targets import attributed_entry_fill

        if (not receipt['complete'] or trade is None or native['ft_is_open']
                or not receipt['fills'] or native['ft_order_side'] != ('sell' if trade['is_short'] else 'buy')):
            return None
        client = receipt['order'].get('clientOrderId')
        if not isinstance(client, str) or not client.startswith('qf-'):
            return None
        oid = str(native['order_id'])
        try:
            with self.consumer.connect() as root:
                root.execute('PRAGMA busy_timeout=50')
                key = (self.gate.scope, self.record['run_id'], native['ft_pair'], oid)
                sealed_table = root.execute("SELECT 1 FROM sqlite_schema WHERE name='live_rule_entry_fills'").fetchone()
                if sealed_table:
                    sealed = root.execute('''SELECT client_id,proof_sha256,body FROM live_rule_entry_fills
                        WHERE scope=? AND run_id=? AND pair=? AND order_id=?''', key).fetchone()
                    if sealed:
                        proof = json.loads(sealed[2])
                        return proof if (sealed == (client,digest(proof),encoded(proof))
                            and proof['venue_receipt_sha256'] == digest(receipt)
                            and proof['trade_id'] == native['ft_trade_id']
                            and proof['native_order_sha256'] == digest(native)) else None
                exists = root.execute("SELECT 1 FROM sqlite_schema WHERE name='live_rule_net_order_offers'").fetchone()
                if not exists:
                    return None
                stored = root.execute('''SELECT order_sha256,body,source FROM live_rule_net_order_offers
                    WHERE scope=? AND client_id=?''', (self.gate.scope, client)).fetchone()
                if not stored:
                    return None
                offer, source = map(json.loads, stored[1:])
                basis = source.get('entry_attribution_basis')
                inventory = source.get('entry_inventory')
                if (basis is None or stored != (digest(offer), encoded(offer), encoded(source))
                        or offer['run_id'] != self.record['run_id']
                        or offer['writer_package_sha256'] != self.record['package_sha256']):
                    return None
                saved = root.execute('''SELECT body FROM live_rule_net_targets
                    WHERE scope=? AND run_id=? AND boundary=? AND targets_sha256=?''',
                    (self.gate.scope, offer['run_id'], offer['signal_at'], offer['targets_sha256'])).fetchone()
                if not saved:
                    return None
                targets = json.loads(saved[0])
                if (saved[0] != encoded(targets) or targets.get('targets_sha256') != offer['targets_sha256']
                        or digest({key: value for key, value in targets.items() if key != 'targets_sha256'})
                        != offer['targets_sha256'] or self._entry_attribution_basis(root,offer,targets,inventory=inventory) != basis
                        or (inventory is not None and inventory['snapshot_sha256'] != source['net_plan']['native_snapshot_sha256'])):
                    return None
                with closing(connect_ro(self.base/'state'/'entry_attempts.sqlite3', self.uid)) as worker:
                    worker.execute('PRAGMA busy_timeout=50')
                    worker.execute('BEGIN')
                    leg = self._target_entry_leg({'record': self.record}, trade, oid,
                        number(str(native['amount'])), root, worker)
                if leg['state'] != 'ADOPTED' or leg['seed']['live_target_order'] != offer:
                    return None
                proof = attributed_entry_fill(basis, offer, receipt, native)
                if proof is None:
                    return None
                root.execute('''CREATE TABLE IF NOT EXISTS live_rule_entry_fills (
                    scope TEXT NOT NULL, run_id TEXT NOT NULL, pair TEXT NOT NULL, order_id TEXT NOT NULL,
                    client_id TEXT NOT NULL, proof_sha256 TEXT NOT NULL, body TEXT NOT NULL,
                    PRIMARY KEY(scope,run_id,pair,order_id), UNIQUE(scope,run_id,client_id))''')
                proof['native_order_sha256'] = digest(native)
                sealed = (client, digest(proof), encoded(proof))
                root.execute('INSERT OR IGNORE INTO live_rule_entry_fills VALUES (?,?,?,?,?,?,?)', (*key, *sealed))
                current = root.execute('''SELECT client_id,proof_sha256,body FROM live_rule_entry_fills
                    WHERE scope=? AND run_id=? AND pair=? AND order_id=?''', key).fetchone()
                return proof if current == sealed else None
        except (OSError, ValueError, KeyError, TypeError, ArithmeticError, sqlite3.Error):
            return None

    def _funding(self,reader,trade,orders):
        with self.consumer.connect()as c:
            row=c.execute('SELECT body FROM live_funding_v1 WHERE run_id=? AND trade_id=?',(self.record['run_id'],trade['id'])).fetchone()
        if row:return json.loads(row[0])
        all_fills=[f for o in orders for f in o['fills']]
        if not all_fills or not all(o['complete']for o in orders):return None
        start=min(int(f['time'])for f in all_fills);end=max(int(f['time'])for f in all_fills)
        symbol=trade['pair'].split('/')[0]+'USDT';before=len(reader.sources)
        data=reader.read('/fapi/v1/income',{'symbol':symbol,'incomeType':'FUNDING_FEE','startTime':start,'endTime':end,'limit':1000,'page':1})
        if type(data)is not list or len(data)>=1000:return None
        if any(x.get('symbol')!=symbol or x.get('incomeType')!='FUNDING_FEE'or x.get('asset')!='USDT'
               or not start<=int(x['time'])<=end for x in data):raise ReadError('live_funding_binding')
        total=sum((number(x['income'])for x in data),Decimal(0))
        native=trade.get('funding_fees')
        value={'amount':str(total),'currency':'USDT','start_time':start,'end_time':end,
               'basis':'EXCHANGE_INCOME_HISTORY_AT_COLLECTION','complete':True,'sources':reader.sources[before:],
               'native_agrees':native is not None and abs(number(str(native))-total)<=Decimal('.00000001')}
        value['complete']=value['native_agrees']
        # A missing or disagreeing native funding observation stays retryable;
        # an empty income page alone must not freeze a zero-cost receipt.
        if not value['complete']:return None
        with self.consumer.connect()as c:
            c.execute('INSERT OR IGNORE INTO live_funding_v1 VALUES(?,?,?)',(self.record['run_id'],trade['id'],encoded(value)))
        return value

    def _external_flows(self,reader,venue):
        """Deposits and withdrawals the balance already shows, for the drawdown stop.

        Read after the balance. Any transfer within FLOW_SETTLE_MS of the
        balance time makes this cycle unknown rather than risk a latched
        stop from a balance and an income list that disagree.
        """
        at=int(utc(venue['observed_at']).timestamp()*1000)
        start=self.gate.flow_cursor()
        through=at-FLOW_SETTLE_MS
        if start is not None and through<=start:
            return {'through_ms':start,'records':[],'sources':[]}
        # Re-read FLOW_LATE_MS before the cursor for late records (deduped by the
        # gate). First cycle: the balance already holds what is read; the gate
        # only seeds it, after checking that none is settling.
        # After an upgrade or a stop the first read starts at the last persisted
        # balance, so transfers made meanwhile are read too.
        seed=self.gate.flow_seed_ms() if start is None else None
        first=through if seed is None else min(through,seed)
        before=len(reader.sources);records=[];low=low0=(first if start is None else start)-FLOW_LATE_MS
        while low<at+FLOW_SETTLE_MS:
            high=min(low+FLOW_WINDOW_MS,at+FLOW_SETTLE_MS)
            for page in range(1,FLOW_MAX_PAGES+1):
                data=reader.read('/fapi/v1/income',{'startTime':low+1,'endTime':high,'limit':1000,'page':page})
                if type(data) is not list:raise ReadError('live_flow_binding')
                records+=data
                if len(data)<1000:break
            else:raise ReadError('live_flow_binding')
            low=high
        flows=[]
        for r in records:
            if type(r) is not dict or type(r.get('incomeType')) is not str:raise ReadError('live_flow_binding')
            if r['incomeType'] not in EXTERNAL_FLOW_TYPES:continue
            if type(r.get('time')) is not int or not low0<r['time']<=at+FLOW_SETTLE_MS:
                raise ReadError('live_flow_binding')
            if r.get('asset')!='USDT':continue  # single-asset margin is required by the venue check
            if abs(r['time']-at)<=FLOW_SETTLE_MS:raise ReadError('live_flow_settling')
            number(r.get('income'));flows.append({k:r.get(k) for k in ('tranId','time','incomeType','income','asset')})
        return {'through_ms':through,'records':flows,'sources':reader.sources[before:]}

    def full_scope(self,current_snapshot,current_control,quote_source,*,collector,quotes=None):
        self._entry_attribution_candidates = []
        entry_attribution_pending = (self._pending_entry_attributions()
            if current_control.get('live_rule_execution') == 'SIGNED_NET_TARGET_V1' else set())
        reader=self.reader_factory(self.cfg['credentials_file'],credential_identity=self.cfg['credentials_identity'])
        venue=reader.snapshot(combined_account_modes=True)
        before_permissions=len(reader.sources);permissions=reader.permissions()
        permission_sources=reader.sources[before_permissions:]
        checked=reconcile(current_snapshot,venue)
        checked['reconciled'] &= all(permissions.values())
        # Query every new or unresolved native order. Terminal complete receipts
        # remain in the same protected consumer DB and are not refetched per tick.
        native_keys=set()
        attribution_candidates = []
        for native in current_snapshot['orders']:
            key=(native['ft_pair'],str(native['order_id']));native_keys.add(key)
            value=self.venue_orders[key]=self._order(reader,native)
            actual=value['order'];native_filled=number(str(native.get('filled')or 0))
            if (native_filled!=number(actual['executedQty'])or
                    str(native.get('ft_order_side')).upper()!=actual.get('side')):
                checked['reconciled']=False
            elif actual.get('clientOrderId') in entry_attribution_pending and value['complete']:
                attribution_candidates.append((native, value))
        # The original return journal can outlive a deleted zero-fill FT model.
        worker=self.base/'state/entry_attempts.sqlite3'
        from executor.account_native_root import connect_ro
        with self.gate.tx()as c:
            held=[r[0]for r in c.execute("SELECT client_order_id FROM account_gate_intents WHERE scope=? AND state IN ('RESERVED','SUBMITTING','UNKNOWN','ORDER_KNOWN')",(self.gate.scope,))]
        with closing(connect_ro(worker,self.uid)) as c:
            c.execute('BEGIN')
            pending=[r for client in held for r in c.execute('SELECT body,order_id FROM account_native_requests WHERE client_id=? AND order_id IS NOT NULL',(client,))]
            requesting=False
            target_request=None
            request_path=self.base/'state/account_request.json'
            if request_path.exists():
                request=read_fixed(request_path,self.uid)
                row=c.execute('SELECT phase FROM account_native_requests WHERE client_id=?',(request['intent']['client_order_id'],)).fetchone()
                requesting=row==('REQUESTED',)
                if requesting:
                    target_request=request
            terminal=[]
            for client in held:
                row=c.execute('''SELECT r.body,w.body,w.seed,n.proof FROM account_native_requests r
                    JOIN live_wire_v1 w ON w.client_id=r.client_id JOIN live_wire_no_orders_v1 n ON n.client_id=r.client_id
                    WHERE r.client_id=? AND r.phase='REJECTED_NO_ORDER' AND r.order_id IS NULL AND w.returned IS NULL
                    AND w.state IN ('REJECTED_NO_ORDER','ADOPTED_NO_ORDER')''',(client,)).fetchone()
                if row:terminal.append((client,)+tuple(json.loads(x)for x in row))
        self.no_order_proofs=[]
        for client,intent,wire,seed,worker_proof in terminal:
            params=wire['params'];sent=params['timestamp'];name=intent['pair']
            if (worker_proof.get('terminal') is not True or type(sent) is not int or params['recvWindow']!=5000
                    or not 10000<=int(self.clock().timestamp()*1000)-sent<3*86400000 or not checked['reconciled']):
                continue
            pair_flat=(not any(pair(p['symbol'])==name for p in venue['positions'])
                       and not any(pair(o['symbol'])==name for o in venue['open_orders']))
            attachment={}
            if not pair_flat:
                attachment=self._held_add_no_order_attachment(current_snapshot,venue,checked,
                    worker,client,intent,wire,seed,worker_proof)
                if attachment is None:
                    continue
            lookup={'symbol':name.split('/')[0]+'USDT','origClientOrderId':client}
            before=len(reader.sources)
            try:reader.read('/fapi/v1/order',lookup)
            except ReadError as error:
                if error.venue_code==-2013:
                    if attachment:
                        negative=reader.sources[before:]
                        if (len(negative)!=1 or negative[0]['endpoint']!='/fapi/v1/order'
                                or negative[0].get('http_status')!=400):
                            continue
                        attachment['venue_query_sha256']=digest({'params':lookup,'response':negative[0]})
                    self.no_order_proofs.append({'scope':self.gate.scope,'intent_id':intent['intent_id'],
                        'client_order_id':client,'run_id':intent['run_id'],'package_sha256':intent['package_sha256'],
                        'request_timestamp':sent,'recvWindow':5000,'venue_code':-2013,'pair_flat':pair_flat,
                        'pair':name,'native_order_absent':True,'observed_at':stamp(self.clock()),**attachment})
        for body,oid in pending:
            body=json.loads(body);key=(body['pair'],str(oid))
            if key not in native_keys and not self.venue_orders.get(key,{}).get('complete'):
                self.venue_orders[key]=self._order(reader,{'ft_pair':body['pair'],'order_id':str(oid)})
        rounds={}
        for trade in current_snapshot['trades']:
            if trade['is_open']:continue
            native_orders=[o for o in current_snapshot['orders']if o['ft_trade_id']==trade['id']]
            receipts=[self.venue_orders[(o['ft_pair'],str(o['order_id']))]for o in native_orders]
            funding=self._funding(reader,trade,receipts)
            if receipts and all(r['complete']for r in receipts)and funding is not None:
                rounds[str(trade['id'])]={'orders':{str(r['order']['orderId']):{
                    'order':r['order'],'fills':r['fills'],'receipt_sha256':digest(r),
                    'original_ref':{'database':'consumer.sqlite3','table':'live_venue_orders_v1','pair':trade['pair'],'order_id':str(r['order']['orderId'])}}
                    for r in receipts},'funding':funding,'complete':True}
        self._target_snapshot = current_snapshot
        target = self._current_target_request(target_request) if checked['reconciled'] and target_request else None
        self._target_bracket = self._target_entry_bracket(reader, target)
        queries=reader.sources[len(venue['sources'])+len(permission_sources):]
        if is_dynamic(self.cfg) and any(s['endpoint']=='/fapi/v1/order' for s in queries):
            # A late lookup may discover an order created after snapshot's balance.
            # Read balance last; only then may that order skip its local reserve.
            latest=reader.account_balance()
            latest['sources']=venue['sources']+latest['sources']
            venue.update(latest)
        self._target_fee = self._target_account_fee(reader, target)
        flows=self._external_flows(reader,venue)
        self.venue=venue;self.reconciled=checked['reconciled']
        source={'venue':venue,'permissions':permissions,'permission_sources':permission_sources,'reconciliation':checked,
                'no_order_queries':queries,
                'no_order_proofs':self.no_order_proofs}
        if self._target_fee is not None:
            source['net_target_commission'] = self._target_fee
        if flows['records']:
            source['external_flows'] = flows
        source_sha=digest(source)
        self.venue_source_sha256 = source_sha
        source_dir=Path(self.consumer.directory)/'live_sources';source_dir.mkdir(mode=0o700,exist_ok=True)
        source_path=source_dir/(source_sha+'.json')
        prior=self.gate.snapshot()['account']
        at=venue['observed_at'];day=at[:10]
        retain=(prior.get('observation')is None or prior.get('risk_day')!=day
                or number(venue['equity'])>number(prior.get('peak_equity')or venue['equity'])or requesting or bool(self.no_order_proofs)
                or bool(flows['records']))
        save_source(source_dir/'LATEST.json',source)
        if retain and not source_path.exists():save_source(source_path,source)
        observation={'environment':'LIVE','exchange':self.cfg['exchange'],'account_id':self.cfg['account_id'],
            'source_kind':'OWNER_ACCOUNT_ALL_WRITERS','source_sha256':source_sha,'observed_at':at,
            'equity':venue['equity'],'position_margin':venue['position_margin'],'pair_notionals':venue['pair_notionals'],
            'unknown_orders':checked['unknown_orders'],'reconciled':checked['reconciled'],'execution_version':self.cfg['source_commit']}
        if is_dynamic(self.cfg):
            observation.update(available_balance=venue['available_balance'],
                reflected_client_order_ids=sorted({str(v['order'].get('clientOrderId'))
                    for v in self.venue_orders.values() if v['order'].get('clientOrderId')
                    and v['order']['status']in('NEW','PARTIALLY_FILLED','FILLED','CANCELED','EXPIRED','EXPIRED_IN_MATCH','REJECTED')}))
        self.gate.set_live_enabled(self.enabled())
        account=self.gate.observe_account(observation,flows={'records':flows['records'],'through_ms':flows['through_ms'],
                                                              'asset_ms':asset_clock(venue.get('account'))})
        if current_control.get('live_rule_execution') == 'SIGNED_NET_TARGET_V1':
            from executor.account_native_client import net_entry_deadline

            try:
                proven = self.clock() < net_entry_deadline(
                    self.record,current_control,self.base/'control/entry_gate.json',self.owner)
            except (OSError, ValueError, KeyError, TypeError):
                proven = False
        else:
            proven = (self.record.get('live_entry_admission') is None
                      or self.consumer.live_entry_authorized(self.record, self.clock()))
        current_control.update(equity=venue['equity'],day_start_equity=account['day_start_equity'],
            peak_equity=account['peak_equity'],day_halt=account['day_halt'],drawdown_halt=account['drawdown_halt'],
            reconciliation='PASS'if checked['reconciled']else'UNKNOWN_OR_FAILED',
            live_venue={'rounds':rounds,'permissions':permissions,'source_sha256':source_sha,
                        'observed_at':at,'reconciliation':checked},
            new_entries_allowed=bool(current_control.get('live_candidate_entry_eligible'))and proven and self.enabled()and checked['reconciled']
                and not current_control.get('capacity_blocker')
                and (is_dynamic(self.cfg) or not account['day_halt'])and not account['drawdown_halt']
                and not account.get('drawdown_pending'))
        if checked['reconciled'] and attribution_candidates:
            trades_by_id = {trade['id']: trade for trade in current_snapshot['trades']}
            self._entry_attribution_candidates = [
                (native, trades_by_id.get(native['ft_trade_id']), receipt)
                for native, receipt in attribution_candidates]
        bundle={self.record['run_id']:{'record':self.record,'snapshot':current_snapshot,'control':current_control,'state_path':self.base/'state'}}
        return observation,account,bundle

    def retain_entry_evidence(self, account, *, eligible):
        # Called after publication of the current gate. Historical proofs stay
        # in SQLite and cannot enlarge or delay the protected control write.
        candidates, self._entry_attribution_candidates = self._entry_attribution_candidates, []
        until = monotonic() + 0.25
        for native, trade, receipt in candidates:
            if monotonic() >= until:
                break
            self._retain_entry_attribution(native, trade, receipt)
        if not is_dynamic(self.cfg):
            return
        try:
            # AccountGate may accept an observation up to 20 seconds old.
            cutoff=self.clock().timestamp()-self.cfg['signal_ttl_seconds']-20
            retain_entry_observation(Path(self.consumer.directory)/'live_sources',
                account['source_sha256'],self.entry_evidence_plan,eligible=eligible,cutoff=cutoff)
        except (OSError,ValueError,KeyError,TypeError) as error:
            LOG.warning('live_entry_observation_unavailable: %s',type(error).__name__)

    def reconcile(self,bundle):
        if self.reconciled:
            for proof in self.no_order_proofs:
                proof=dict(proof,source_sha256=digest(json.loads((Path(self.consumer.directory)/'live_sources/LATEST.json').read_bytes())))
                self.gate.settle_venue_no_order(proof['intent_id'],proof)
            return super().reconcile(bundle)

    def _held_add_no_order_attachment(self,snapshot,venue,checked,worker_path,client,intent,wire,seed,proof):
        from executor.account_native_root import connect_ro
        from executor.freqtrade_consumer import _json

        target=(intent.get('position_plan') or {}).get('live_target_order') or {}
        params=wire['params'];name=intent['pair']
        if (target.get('action')!='ADD' or target!=seed.get('live_target_order') or seed.get('kind')!='ENTRY'
                or self.record.get('account_gate_scope',{}).get('entry_mode')!='STRATEGY'
                or intent.get('run_id')!=wire.get('run_id') or intent['run_id']!=self.record['run_id']
                or intent.get('package_sha256')!=self.record['package_sha256']
                or target.get('client_order_id')!=client or intent.get('client_order_id')!=client
                or params.get('newClientOrderId')!=client or target.get('reduce_only') is not False
                or params.get('reduceOnly') not in (None,False)
                or proof.get('request_timestamp')!=params['timestamp'] or proof.get('recvWindow')!=params['recvWindow']
                or name!=target.get('pair') or name!=seed.get('pair') or name!=wire.get('symbol')
                or intent.get('signal_at')!=target.get('signal_at') or intent['signal_at']!=seed.get('signal_at')
                or target.get('side')!=wire.get('side') or target.get('order_type')!=wire.get('type')
                or target.get('limit_price')!=wire.get('price') or target.get('amount')!=wire.get('amount')):
            return None
        if (any(o.get('clientOrderId')==client for o in venue['open_orders'])
                or any(v['order'].get('clientOrderId')==client for v in self.venue_orders.values())
                or snapshot['snapshot_sha256']!=sha256(_json({'trades':snapshot['trades'],'orders':snapshot['orders']}))):
            return None
        held_trade=self._held_target_add_trade(snapshot,venue,checked,intent,target)
        if held_trade is None:
            return None
        trade,birth,identity,held=held_trade
        if (type(seed.get('trade_id')) is not int or seed['trade_id']!=trade['id']
                or seed.get('target_trade')!=identity):
            return None
        try:
            with self.gate.tx() as root, closing(connect_ro(worker_path,self.uid)) as worker:
                worker.execute('BEGIN')
                row=self.gate._row(root,intent['intent_id'])
                if (not row or row['state'] not in ('SUBMITTING','UNKNOWN') or row['order_id'] is not None
                        or any(row['body'].get(k)!=v for k,v in intent.items())):
                    return None
                original=self._target_entry_leg(item={'record':self.record},trade=trade,
                    oid=identity['entry_order_id'],quantity=number(str(birth['amount'])),root=root,worker=worker)
        except ContractError:
            return None
        if original['state']!='ADOPTED' or original['seed']['live_target_order']['action']!='OPEN':
            return None
        return dict(trade_id=trade['id'],held_quantity=str(held),native_snapshot_sha256=snapshot['snapshot_sha256'],
            worker_wire_sha256=digest({'intent':intent,'wire':wire,'seed':seed,'no_order':proof}))

    def _held_target_add_trade(self,snapshot,venue,checked,body,target):
        name=body['pair']
        trades=[t for t in snapshot['trades'] if t['is_open'] and t['pair']==name]
        if (len(trades)!=1 or type(target.get('trade_id')) is not int
                or trades[0]['id']!=target['trade_id'] or trades[0]['strategy']!=body['strategy_id']):
            return None
        trade=trades[0];side='sell' if trade['is_short'] else 'buy'
        held=number(venue['quantities'].get(name,'0'))
        expected=number(checked['expected_quantities'].get(name,'0'))
        direction=-1 if trade['is_short'] else 1
        if held*direction<=0 or expected*direction<=0 or target.get('side')!=side:
            return None
        entries=[o for o in snapshot['orders'] if o['ft_trade_id']==trade['id'] and o['ft_order_side']==side]
        if not entries:
            return None
        birth=min(entries,key=lambda o:o['id'])
        return trade,birth,native_target_trade_identity(trade,birth),held

    def terminal_cancel(self,item,local,native):
        if local['order_id']is None:return None
        body=local['body'];value=self.venue_orders.get((body['pair'],str(local['order_id'])))
        if (not value or not value['complete']or number(value['order']['executedQty'])!=0
                or value['order']['status']not in('CANCELED','EXPIRED','EXPIRED_IN_MATCH','REJECTED')):return None
        return {'schema_version':1,'order_id':str(local['order_id']),'pair':body['pair'],
                'venue_receipt_sha256':digest(value),'source':'EXCHANGE_TERMINAL_ZERO_FILL'}

    def terminal_target_add(self,item,local,native):
        from executor.account_native_root import connect_ro
        from executor.freqtrade_consumer import _json

        oid=local['order_id']
        if not oid or local['phase']!='ORDER_RETURNED' or native!=('ORDINARY_BOUND',str(oid)):
            return None
        body=local['body'];name=body['pair'];client=body['client_order_id']
        target=body['position_plan']['live_target_order']
        original=self.terminal_cancel(item,local,native)
        if original is None:
            return None
        value=self.venue_orders[(name,str(oid))];order=value['order']
        if (value['fills']!=[] or str(order.get('orderId'))!=str(oid)
                or pair(order['symbol'])!=name or order.get('clientOrderId')!=client
                or order.get('side')!=target.get('side','').upper() or order.get('reduceOnly') is not False):
            return None

        snapshot=item['snapshot'];control=item['control'];source=control['live_venue'];venue=self.venue
        if (not self.reconciled or control['reconciliation']!='PASS' or source['reconciliation']['reconciled'] is not True
                or source['source_sha256']!=self.venue_source_sha256 or source['observed_at']!=venue['observed_at']
                or not timedelta(0)<=self.clock()-utc(source['observed_at'])<=timedelta(seconds=20)
                or snapshot['snapshot_sha256']!=control['snapshot_sha256']
                or snapshot['snapshot_sha256']!=sha256(_json({'trades':snapshot['trades'],'orders':snapshot['orders']}))):
            return None
        if (any(o['ft_pair']==name and str(o['order_id'])==str(oid) for o in snapshot['orders'])
                or any(o['symbol']==order['symbol'] and (str(o.get('orderId'))==str(oid)
                           or o.get('clientOrderId')==client) for o in venue['open_orders'])):
            return None
        held_trade=self._held_target_add_trade(snapshot,venue,source['reconciliation'],body,target)
        if held_trade is None:
            return None
        trade,birth,identity,held=held_trade
        try:
            with self.gate.tx() as root, closing(connect_ro(item['state_path']/'entry_attempts.sqlite3',self.uid)) as worker:
                worker.execute('BEGIN')
                birth_proof=self._target_entry_leg(item,trade,identity['entry_order_id'],number(str(birth['amount'])),root,worker)
                leg=self._target_entry_leg(item,trade,str(oid),number(order['origQty']),root,worker)
        except ContractError:
            return None
        returned=leg['returned']
        if (birth_proof['seed']['live_target_order']['action']!='OPEN' or birth_proof['state']!='ADOPTED'
                or leg['request']!=body or leg['state']!='ADOPTED' or leg['seed'].get('target_trade')!=identity
                or returned.get('status') not in ('canceled','expired','rejected') or returned.get('filled') is None
                or number(str(returned['filled']))!=0):
            return None

        source_dir=Path(self.consumer.directory)/'live_sources'
        source_path=source_dir/(source['source_sha256']+'.json')
        raw=read_fixed_bytes(source_dir/'LATEST.json',self.owner,LIVE_SOURCE_BYTES)
        if sha256(raw)!=source['source_sha256']:
            return None
        if not source_path.exists():
            atomic_bytes(source_path,raw,maximum=LIVE_SOURCE_BYTES)
        return dict(source='ORIGINAL_LIVE_ZERO_FILL_ADD',scope=self.gate.scope,source_sha256=source['source_sha256'],
            intent_id=body['intent_id'],client_order_id=client,run_id=body['run_id'],package_sha256=body['package_sha256'],
            pair=name,order_id=self.scoped_order_id(oid,name),trade_id=trade['id'],observed_at=source['observed_at'],
            held_quantity=str(held),terminal_status=order['status'],executed_quantity='0',fill_count=0,
            venue_receipt_sha256=original['venue_receipt_sha256'],native_snapshot_sha256=snapshot['snapshot_sha256'],
            worker_wire_sha256=digest(leg))

    def update(self,*args,**kwargs):
        self.entry_evidence_plan=None
        result=super().update(*args,**kwargs)
        result['live_enabled']=self.enabled();result['environment']='LIVE'
        return result
