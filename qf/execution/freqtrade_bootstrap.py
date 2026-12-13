"""Trusted version-bound bootstrap. Execute ONLY inside the OS sandbox.

The parent prepares /input, /control (read-only) and /state (bounded persistent).
No package Python is imported until official Worker loads it inside that sandbox.
This is not a Python security boundary; the external OS sandbox is mandatory.
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from contextlib import closing
from contextvars import ContextVar
import fcntl
import hashlib
import inspect
import importlib.util
import json
import logging
from logging.handlers import RotatingFileHandler
from math import isfinite
import os
import re
from pathlib import Path
import sqlite3

FREQTRADE_LOG = "/state/freqtrade.log"
LIVE_MAINTENANCE_SCHEMA = "native_live_maintenance_ft11_v1"
LIVE_RETIREMENT_RUNTIME_SCHEMA = "native_live_retirement_ft11_v1"
LIVE_GENERATION_SCHEMAS = (LIVE_MAINTENANCE_SCHEMA, LIVE_RETIREMENT_RUNTIME_SCHEMA)
NATIVE_BOOTSTRAP_BYTES = 200_000
LIVE_NET_WORKER_OVERLAY_FILES = (
    'executor/account_native_client.py',
    'executor/account_native_ordinary.py',
    'executor/live_orders_v1.py',
    'executor/position_policy.py',
)


def execution_environment(binding):
    # Historical seven-file TEST support predates the separate mode module.
    scope=binding.get('account_gate_scope',{})
    if binding.get('mode')=='DRYRUN' and scope.get('environment')=='TEST' and scope.get('live_enabled')is False:
        return 'TEST'
    from executor.execution_environment import environment
    return environment(binding)

def exchange_mode_matches(binding, config):
    return (type(config)is dict and type(config.get('dry_run'))is bool
            and config['dry_run']is(execution_environment(binding)=='TEST'))

def order_id_valid(binding, value):
    if execution_environment(binding)=='TEST':
        return type(value)is str and re.fullmatch(r'dry_run_[A-Za-z0-9_./:-]{1,248}',value)is not None
    from executor.execution_environment import order_id_valid as live_order_id_valid
    return live_order_id_valid(value,binding['mode'])

def stamp():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def process_start_ticks():
    return int(Path("/proc/self/stat").read_text().rsplit(")", 1)[1].split()[19])


def parsed(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def atomic(path, value):
    p = Path(path)
    raw = json.dumps(value, sort_keys=True, allow_nan=False).encode()
    # The optional gap snapshot must not displace heartbeat fields or cross
    # current_snapshot's 16 KiB read limit. The pending gaps stay in memory.
    if len(raw) > 16384 and p.name == "guardian_heartbeat.json" and "entry_observation_gaps" in value:
        original = dict(value)
        del original["entry_observation_gaps"]
        raw = json.dumps(original, sort_keys=True, allow_nan=False).encode()
    with open(str(p) + ".tmp", "wb") as f:
        f.write(raw); f.flush(); os.fsync(f.fileno())
    os.replace(str(p) + ".tmp", p)
    directory = os.open(p.parent, os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0))
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def read_json(path):
    def pairs(rows):
        out = {}
        for k, v in rows:
            if k in out:
                raise ValueError("duplicate_key")
            out[k] = v
        return out
    raw = Path(path).read_bytes()
    if len(raw) > 50_000:
        raise ValueError("bounded_control_required")
    return json.loads(raw, object_pairs_hook=pairs,
                      parse_constant=lambda _: (_ for _ in ()).throw(ValueError("nonfinite")))


def live_config_stream(values):
    import io
    config = read_json('/input/config.json')
    config['exchange'].update(values)
    return io.StringIO(json.dumps(config))


def native_control_owner():
    """Return this fixed bwrap mapping's view of host-Root owned read-only files.

    The Root launcher checks original ownership and hashes before dropping UID.
    This is a namespace consistency check, not a claim that an overflow UID by
    itself proves Root ownership. Only the observed native mapping is accepted.
    """
    def text(path, maximum=16384):
        raw = Path(path).read_bytes()
        if len(raw) > maximum:
            raise RuntimeError('native_mapping_bound')
        return raw.decode('ascii')
    if os.getuid() != 65532 or os.getgid() != 65532:
        raise RuntimeError('native_mapping_worker_uid')
    for kind in ('uid', 'gid'):
        rows = [line.split() for line in text('/proc/self/' + kind + '_map', 4096).splitlines()]
        if rows != [['65532', '0', '1']]:
            raise RuntimeError('native_mapping_unexpected')
    owner = int(text('/proc/sys/kernel/overflowuid', 64).strip())
    group = int(text('/proc/sys/kernel/overflowgid', 64).strip())
    if owner != 65534 or group != owner:
        raise RuntimeError('native_mapping_overflow_changed')
    mounts = {}
    for line in text('/proc/self/mountinfo', 65536).splitlines():
        fields = line.split(' - ', 1)[0].split()
        if len(fields) < 6:
            raise RuntimeError('native_mount_record')
        mounts[fields[4]] = fields[5].split(',')
    if not all('ro' in mounts.get(path, []) and 'rw' not in mounts[path]
               for path in ('/input', '/control')):
        raise RuntimeError('native_mapping_readonly_mounts_required')
    return owner


def live_maintenance_binding(binding, input_root=Path("/input"), control_root=Path("/control"),
                             identity_path=Path("/qf-live-maintenance.json")):
    """Read the Root-mounted runtime identity without changing the order identity."""
    import stat
    if not os.path.lexists(identity_path):
        return None
    owner = native_control_owner()

    def protected(path, limit=50000):
        st = path.lstat()
        if (path.resolve() != path or not stat.S_ISREG(st.st_mode) or st.st_uid != owner
                or st.st_nlink != 1 or st.st_mode & 0o022 or not 0 < st.st_size <= limit
                or not os.statvfs(path).f_flag & os.ST_RDONLY):
            raise RuntimeError("native_live_maintenance_protected_input")
        return path.read_bytes()

    identity_raw = protected(identity_path)
    identity = read_json(identity_path)
    scope = binding.get("account_gate_scope", {})
    schema = identity.get('schema') if type(identity) is dict else None
    retirement = schema == LIVE_RETIREMENT_RUNTIME_SCHEMA
    overlay = 'wire_sha256' if retirement else 'entry_switch_sha256'
    if (type(identity) is not dict or set(identity) != {"schema", "original_binding_sha256",
            "profile", "profile_sha256", overlay, "bootstrap_sha256"}
            or schema not in LIVE_GENERATION_SCHEMAS or binding.get("mode") != "LIVE"
            or binding.get("freqtrade_version_required") != ('2026.11' if retirement else '2026.10')
            or (not retirement and scope.get("terminal_model_delete_v2"))
            or binding.get("account_execution_role") != "ORIGINAL_STRATEGY"
            or "daily_config_sha256" in binding
            or identity["bootstrap_sha256"] != hashlib.sha256(protected(Path(__file__).resolve(), limit=NATIVE_BOOTSTRAP_BYTES)).hexdigest()
            or identity["original_binding_sha256"] != hashlib.sha256(protected(input_root / "binding.json")).hexdigest()):
        raise RuntimeError("native_live_maintenance_original_binding")
    profile = identity["profile"]
    if (type(profile) is not dict or set(profile) != {"schema_version", "engine", "readonly_runtime_mounts"}
            or profile["schema_version"] != 1 or type(profile.get("engine")) is not dict
            or profile["engine"].get("freqtrade_version") != "2026.11"
            or profile["engine"].get("platform") != "linux/amd64"
            or identity["profile_sha256"] != hashlib.sha256(
                json.dumps(profile, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()):
        raise RuntimeError("native_live_maintenance_profile_binding")
    switch_path = control_root / "owner_live_switch.json"
    switch_raw = protected(switch_path)
    switch = json.loads(switch_raw)
    if (switch.get("schema_version") != 1
            or switch.get("source_commit") != scope.get("source_commit")
            or any(switch.get(k) != binding[k] for k in ("run_id", "package_sha256"))):
        raise RuntimeError("native_live_maintenance_exit_only_switch")
    if retirement:
        wire = input_root/'qf_daily_support/executor/live_orders_v1.py'
        if (type(switch.get('enabled')) is not bool or profile != binding.get('execution_profile')
                or identity['profile_sha256'] != binding.get('execution_profile_sha256')
                or identity['wire_sha256'] != hashlib.sha256(protected(wire)).hexdigest()):
            raise RuntimeError('native_live_retirement_runtime_binding')
    elif (identity['entry_switch_sha256'] != hashlib.sha256(switch_raw).hexdigest()
          or switch.get('enabled') is not False or switch.get('manage_existing') is not True):
        raise RuntimeError('native_live_maintenance_exit_only_switch')
    return dict(identity, identity_sha256=hashlib.sha256(identity_raw).hexdigest())


class EntryGuard:
    """Final order gate plus persistent same-signal suppression.

    Control is produced by the protected external DB/market reconciler, NOT by
    strategy code. Missing, expired or mismatched control denies new exposure.
    Reducing orders bypass entry halts so stored positions are still managed.
    """
    def __init__(self, binding, control, state, *, paper_process=None, maintenance=None):
        self.binding, self.control, self.state = binding, Path(control), Path(state)
        self.paper_process = paper_process
        self.maintenance = maintenance
        self.db = self.state / "entry_attempts.sqlite3"
        self.context = ContextVar("qf_order_signal", default=None)
        c = sqlite3.connect(self.db)
        try:
            with c:
                c.execute("CREATE TABLE IF NOT EXISTS signals (key TEXT PRIMARY KEY, at TEXT NOT NULL)")
                c.execute("CREATE TABLE IF NOT EXISTS order_bindings (pair TEXT, order_id TEXT, signal_at TEXT, kind TEXT, at TEXT, PRIMARY KEY(pair,order_id))")
        finally:
            c.close()

    def allow(self, *, now=None, target=None):
        if self.maintenance is not None:
            return False, "native_live_maintenance_entries_closed"
        from executor.position_policy import is_dynamic, LEGACY_POLICY, drawdown_hit
        now = now or datetime.now(timezone.utc)
        try:
            c = read_json(self.control)
            retirement = c.get('live_retirement')
            if self.binding.get('mode') == 'LIVE' and retirement and parsed(retirement['execute_at']) <= now:
                return False, 'signed_retirement_close_only'
            if self.paper_process is not None and c.get('paper_process') != self.paper_process:
                return False, 'paper_process_unobserved'
            source=c.get('entry_authority')
            expiry=parsed(self.binding['expires_at'])
            if self.binding.get('mode') == 'LIVE' and self.binding.get('live_entry_admission') is not None:
                from executor.execution_environment import entry_deadline

                expiry = entry_deadline(self.binding)
            if target is not None:
                from executor.account_native_client import net_entry_deadline

                if c.get('live_target_order') != target or c.get('live_rule_execution') != 'SIGNED_NET_TARGET_V1':
                    return False, 'entry_control_closed'
                expiry = min(net_entry_deadline(self.binding,c,self.control,self.control_owner),
                             parsed(target['valid_until']))
            if source is not None:
                if (self.binding.get('mode')!='DRYRUN' or source.get('entry_authority_version')!=1
                        or source.get('writer_run_id')!=self.binding['run_id']
                        or source!=c.get('account_gate',{}).get('entry_source')
                        or parsed(source['selected_at'])>now):
                    return False,'entry_control_source_changed'
                expiry=parsed(source['expires_at'])
            if (c["package_sha256"] != self.binding["package_sha256"]
                    or c["run_id"] != self.binding["run_id"]
                    or not c["observed_at"].endswith("Z") or not c["valid_until"].endswith("Z")
                    or parsed(c["observed_at"]) > now
                    or (now - parsed(c["observed_at"])).total_seconds() > 20
                    or parsed(c["valid_until"]) <= now
                    or expiry <= now
                    or c["reconciliation"] != "PASS" or c["new_entries_allowed"] is not True):
                return False, "entry_control_closed"
            equity, day, peak = (Decimal(c[k]) for k in ("equity", "day_start_equity", "peak_equity"))
            if not all(x.is_finite() and x > 0 for x in (equity, day, peak)):
                return False, "risk_basis_invalid"
            policy=self.binding.get('account_gate_scope',{}).get('account_policy',LEGACY_POLICY)
            if ((not is_dynamic(self.binding) and drawdown_hit(equity,day,Decimal(policy['daily_loss_fraction'])))
                    or drawdown_hit(equity,peak,Decimal(policy['drawdown_fraction']))):
                return False, "loss_limit"
            return True, "PASS"
        except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError, InvalidOperation):
            return False, "entry_control_unavailable"

    def active_retirement(self):
        if (self.binding.get('mode') != 'LIVE' or (self.maintenance is not None
                and self.maintenance.get('schema') != LIVE_RETIREMENT_RUNTIME_SCHEMA)):
            return None
        from executor.account_native_client import check_entry_control, read_fixed

        try:
            control = read_fixed(self.control, self.control_owner, 50_000)
            now = datetime.now(timezone.utc)
            check_entry_control(self.binding, control, now=now)
            plan = control.get('live_retirement')
            if (type(plan) is dict and plan['writer_run_id'] == self.binding['run_id']
                    and plan['writer_package_sha256'] == self.binding['package_sha256']
                    and parsed(plan['execute_at']) <= now < parsed(plan['expires_at'])
                    and control.get('new_entries_allowed') is False and control.get('reconciliation') == 'PASS'
                    and control.get('account_gate', {}).get('live_enabled') is True):
                return plan
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass
        return None


    def commission_quote_for(self,pair,signal_at,marker):
        from executor.account_native_client import read_fixed,need
        if self.binding.get('execution_commission_read') is None:
            need(not marker,'account_commission_marker_without_policy')
            return None
        from executor.account_native_client import check_entry_control
        from executor.current_commission import check_quote,base_quote
        need(type(marker) is str and marker,'account_commission_signal_marker_required')
        quote=json.loads(marker)
        control=read_fixed(self.control,self.control_owner,50_000)
        now=datetime.now(timezone.utc)
        check_entry_control(self.binding,control,now=now)
        check_quote(self.binding,quote,pair,signal_at,now=now)
        need(control.get('commission_quotes',{}).get(pair)==base_quote(quote),
             'account_cached_signal_commission_changed')
        return quote

    def reserve_signal(self, pair, signal_at, direction, *, now=None):
        allowed, reason = self.allow(now=now)
        if not allowed:
            return False, reason
        raw = f'{self.binding["run_id"]}|{pair}|{signal_at}|{direction}'.encode()
        key = hashlib.sha256(raw).hexdigest()
        c = sqlite3.connect(self.db, timeout=5)
        try:
            with c:
                c.execute("INSERT INTO signals VALUES(?,?)", (key, stamp()))
            return True, key
        except sqlite3.IntegrityError:
            return False, "signal_already_attempted"
        finally:
            c.close()

    def validate_exit_order(self, kwargs, exchange):
        """Read the SAME native ORM object after cancel/replace, before create.

        No refresh/commit, quantity rewrite or retry. Entry halts still do not
        block a proven reduction; reduceOnly alone is not dry-run protection.
        """
        context = self.context.get()
        if (type(context) is not dict or context.get("kind") != "EXIT"
                or exchange is None or context.get("exchange") is not exchange):
            return False, "exit_context_required"
        try:
            trade = context["trade"]
            if (type(trade.id) is not int or trade.id <= 0 or trade.id != context["trade_id"]
                    or trade.pair != context["pair"] or trade.pair != kwargs["pair"]
                    or trade.pair not in self.binding["pairs"]
                    or trade.strategy != self.binding["strategy_class"]
                    or trade.is_open is not True or kwargs.get("initial_order") is not False
                    or kwargs["side"] != trade.exit_side):
                return False, "exit_trade_binding_or_closed"
            amount, current, rate, leverage = (Decimal(str(v)) for v in
                (kwargs["amount"], trade.amount, kwargs["rate"], kwargs["leverage"]))
            if (not all(v.is_finite() and v > 0 for v in (amount,current,rate,leverage))
                    or leverage != Decimal(str(trade.leverage))):
                return False, "exit_order_fields"
            orders = list(trade.orders)
            if not 0 < len(orders) <= 5000:
                return False, "exit_native_orders_unavailable"
            entered, exited = Decimal(0), Decimal(0)
            for order in orders:
                filled = Decimal(str(order.filled))
                if (order.ft_trade_id != trade.id or order.ft_pair != trade.pair
                        or order.ft_is_open is not False
                        or order.status not in ("closed","canceled","cancelled","expired","rejected")
                        or order.ft_order_side not in (trade.entry_side,trade.exit_side,"stoploss")
                        or not filled.is_finite() or filled < 0):
                    return False, "exit_native_orders_unresolved"
                if order.ft_order_side == trade.entry_side: entered += filled
                else: exited += filled
            remaining = entered - exited
            # Same consistency tolerance as collect_native; never permits an
            # amount above either current native amount or filled remainder.
            tolerance = max(Decimal("0.00000001"), entered * Decimal("0.000001"))
            if remaining <= 0 or abs(current-remaining) > tolerance or amount > min(current,remaining):
                return False, "exit_stale_amount_or_remaining"
        except (ValueError,KeyError,TypeError,AttributeError,InvalidOperation):
            return False, "exit_native_fields_unavailable"
        return True, "REDUCING_ORDER"

    def validate_order(self, kwargs, *, now=None, exchange=None):
        if kwargs.get("reduceOnly") is True:
            return self.validate_exit_order(kwargs, exchange)
        from executor.position_policy import is_dynamic, LEGACY_POLICY
        if self.binding.get('mode')=='LIVE':
            try:
                switch=read_json(self.control.parent/'owner_live_switch.json')
                if (switch.get('enabled')is not True or switch.get('schema_version')!=1
                        or switch.get('source_commit')!=self.binding['account_gate_scope']['source_commit']
                        or any(switch.get(k)!=self.binding[k]for k in('run_id','package_sha256'))):
                    return False,'owner_live_switch_OFF'
            except(OSError,ValueError,KeyError):return False,'owner_live_switch_unknown'
        context = self.context.get() or {}
        target = context.get('live_target_order')
        if kwargs.get("initial_order") is False:
            from executor.account_native_ordinary import target_add_trade
            if self.binding.get('mode') != 'LIVE' or not target_add_trade(self, target):
                return False, "position_addition_not_enabled"
        allowed, reason = self.allow(now=now, target=target) if target is not None else self.allow(now=now)
        if not allowed:
            return False, reason
        try:
            amount, rate, leverage = (Decimal(str(kwargs[k])) for k in ("amount", "rate", "leverage"))
            dynamic=is_dynamic(self.binding)
            cap = None if dynamic else Decimal(str(self.binding['leverage_max']))
            if (kwargs["pair"] not in self.binding["pairs"]
                    or not all(x.is_finite() and x > 0 for x in (amount, rate, leverage))
                    or leverage<1 or (not dynamic and (leverage!=Decimal(LEGACY_POLICY['max_leverage'])
                    or cap<1 or amount*rate>Decimal(LEGACY_POLICY['max_order_notional'])))):
                return False, "entry_order_limit"
        except (ValueError, KeyError, TypeError, InvalidOperation):
            return False, "entry_order_fields"
        return True, "PASS"

    def note_order(self, kwargs, result):
        signal = self.context.get()
        pair, order_id = kwargs["pair"], str(result["id"])
        if not order_id_valid(self.binding,order_id):
            raise RuntimeError("non_dryrun_order_id")
        c = sqlite3.connect(self.db)
        try:
            with c:
                c.execute("INSERT OR IGNORE INTO order_bindings VALUES(?,?,?,?,?)",
                    (pair, order_id, signal["signal_at"] if signal else "UNKNOWN",
                     signal["kind"] if signal else "UNKNOWN", stamp()))
        finally:
            c.close()


def loaded_strategy_source(binding, strategy, *, input_root=Path("/input")):
    """Use the official resolver location, also bound to loaded method code.

    Freqtrade's resolver execs a module without registering it in sys.modules;
    inspect.getfile(class) therefore reports a built-in even for Python source.
    """
    declared = getattr(strategy, "__file__", None)
    if type(declared) is not str:
        raise RuntimeError("loaded_strategy_source_mismatch")
    source = Path(declared)
    expected = input_root / "strategies/strategy.py"
    function = inspect.unwrap(type(strategy).populate_indicators)
    code = getattr(function, "__code__", None)
    if (source != expected or source.is_symlink() or source.resolve() != source
            or not source.is_file() or code is None
            or Path(code.co_filename).resolve() != source
            or type(strategy).__name__ != binding["strategy_class"]
            or hashlib.sha256(source.read_bytes()).hexdigest() != binding["strategy_sha256"]):
        raise RuntimeError("loaded_strategy_source_mismatch")
    return source


def verify_loaded_parameters(binding, strategy, source, *, input_root=Path("/input")):
    """Verify exact prepared parameter mode after official StrategyResolver.

    Flat source-frozen metadata must never enter the official sidecar branch.
    The standalone trusted AST helper is pinned by the prepared binding.
    """
    mode = binding["params_mode"]
    side = input_root / "strategies/strategy.json"
    if mode == "SOURCE_FROZEN_METADATA":
        if side.exists():
            raise RuntimeError("unexpected_parameter_sidecar")
        raw_path = input_root / "params.json"
        helper = input_root / "qf_source_frozen_params.py"
        for path, expected in ((raw_path, binding["params_sha256"]),
                               (helper, binding["source_frozen_validator_sha256"])):
            if path.is_symlink() or not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
                raise RuntimeError("source_frozen_input_hash_mismatch")
        spec = importlib.util.spec_from_file_location("qf_pinned_source_frozen_params", helper)
        validator = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(validator)
        try:
            metadata = validator.projection(raw_path.read_bytes(), source.read_bytes(), binding["strategy_class"])
            if metadata != binding["source_frozen_metadata"]:
                raise RuntimeError("source_frozen_binding_mismatch")
            validator.check_loaded(strategy, metadata)
        except validator.FrozenMetadataError as e:
            raise RuntimeError("source_frozen_" + str(e)) from None
        return
    if mode == "OFFICIAL_SIDECAR":
        if side.is_symlink() or hashlib.sha256(side.read_bytes()).hexdigest() != binding["params_sha256"]:
            raise RuntimeError("loaded_sidecar_hash_mismatch")
        params = read_json(side)
    elif mode == "DEFAULTS":
        if side.exists():
            raise RuntimeError("unexpected_parameter_sidecar")
        params = {}
    else:
        raise RuntimeError("unknown_parameter_mode")
    if getattr(strategy, "_ft_params_from_file", {}) != params.get("params", {}):
        raise RuntimeError("loaded_strategy_parameters_mismatch")
    if binding.get('freqtrade_version_required') in ('2026.10', '2026.11'):
        verify_parameter_values(strategy,params.get('params',{}))


def verify_engine_runtime(binding, *, mini_paper=False, maintenance=None):
    """Independent engine files/interpreter checks; never a host identity claim."""
    import freqtrade,sys,platform
    version = (maintenance['profile']['engine']['freqtrade_version'] if maintenance is not None
               else binding.get('freqtrade_version_required','2026.9'))
    if type(version) is not str or freqtrade.__version__ != version:
        raise RuntimeError('freqtrade_bound_version_required')
    if version == '2026.9':
        if mini_paper:
            raise RuntimeError('mini_paper_input_requires_arm64_test')
        return {}
    from executor import account_native_client as client
    profile = maintenance['profile'] if maintenance is not None else binding.get('execution_profile')
    paper_binding = type(profile) is dict and profile.get('scope') == 'MINI_UNSIGNED_PAPER_TEST_V1'
    # An older .10 run may retain its own immutable support module.
    old_hub = client.OFFICIAL_FT10_ENGINE
    hub_version = old_hub['freqtrade_version'] == version
    hub_engine_for = getattr(client, 'hub_engine_for', None)
    if not hub_version and hub_engine_for is not None:
        hub_version = hub_engine_for(version) is not None
    supported = (version in getattr(client, 'MINI_PAPER_ENGINES', {}) if mini_paper
                 else hub_version or maintenance is not None)
    if not supported or (paper_binding and not mini_paper):
        raise RuntimeError('freqtrade_bound_version_required')
    label = 'official_' + version.replace('.', '_')
    if (binding.get('mode') not in ('DRYRUN','LIVE') or 'native_profile_sha256' not in binding
            or binding.get('account_gate_scope',{}).get('environment') != execution_environment(binding)
            or sys.version_info[:2] != (3,14)):
        raise RuntimeError(label + '_native_TEST_runtime_required')
    if maintenance is not None:
        if mini_paper or execution_environment(binding) != 'LIVE':
            raise RuntimeError('native_live_maintenance_environment')
        engine = profile['engine']
        machines = ('x86_64','amd64')
    elif mini_paper:
        engine = client.native_paper_engine(binding)
        machines = ('arm64','aarch64')
    else:
        if version == old_hub['freqtrade_version']:
            client.model_sdk_files(binding)
            if binding['execution_profile']['engine'] != old_hub:
                raise RuntimeError('account_fixed_engine_profile_required')
            engine = old_hub
        else:
            engine = client.native_hub_engine(binding)
        machines = ('x86_64','amd64')
    if platform.machine() not in machines or sys.executable != engine['python_entry']:
        raise RuntimeError(label + '_native_TEST_runtime_required')
    with open('/proc/self/exe','rb') as f:binary=f.read(16_000_001)
    if len(binary)>16_000_000 or hashlib.sha256(binary).hexdigest()!=engine['python_entry_sha256']:
        raise RuntimeError(label + '_interpreter_changed')
    from freqtrade.freqtradebot import FreqtradeBot
    from freqtrade.persistence import Trade
    if maintenance is None:
        sdk = client.model_sdk_identity(FreqtradeBot, Trade, binding)
        profile_sha256 = binding['execution_profile_sha256']
    else:
        # Keep using the original account support. Its SDK selector correctly
        # recognizes the original binding as 2026.10, not this runtime generation.
        root = Path(inspect.getfile(FreqtradeBot)).resolve().parent
        if Path(inspect.getfile(Trade)).resolve() != root / 'persistence/trade_model.py':
            raise RuntimeError('native_live_maintenance_sdk_source')
        sdk = dict(engine['sdk_sha256'])
        for leaf, expected in sdk.items():
            file = root / leaf
            if (not file.is_file() or file.resolve() != file or file.stat().st_size >= 500000
                    or hashlib.sha256(file.read_bytes()).hexdigest() != expected):
                raise RuntimeError('native_live_maintenance_sdk_pin')
        profile_sha256 = maintenance['profile_sha256']
    facts = {'execution_profile_sha256':profile_sha256, 'engine_image':engine['image'],
             'engine_platform':engine['platform'],'python_entry_sha256':engine['python_entry_sha256'],
             'sdk_sha256':sdk}
    if maintenance is not None:
        facts['live_maintenance_sha256'] = maintenance['identity_sha256']
    return facts


def verify_parameter_values(strategy, values):
    """10's loader can ignore unknown names or load=False; metadata is not application."""
    from executor.execution_environment import unlimited_open_trades
    supplied={name:param for name,param in strategy.enumerate_parameters()}
    special={'roi','stoploss','trailing','max_open_trades'}
    for space,group in values.items():
        if space in special:continue
        for name,expected in group.items():
            param=supplied.get(name)
            if (param is None or param.space!=space or param.load is not True
                    or getattr(strategy,name,None) is not param or param.value!=expected):
                raise RuntimeError('loaded_strategy_parameter_value_mismatch')
    for space,attr in (('stoploss','stoploss'),('max_open_trades','max_open_trades')):
        if space in values and any(k!=attr or (getattr(strategy,k,None)!=v and not (attr=='max_open_trades' and unlimited_open_trades(getattr(strategy,k,None)) and unlimited_open_trades(v))) for k,v in values[space].items()):
            raise RuntimeError('loaded_strategy_special_parameter_mismatch')
    if 'trailing' in values:
        allowed={'trailing_stop','trailing_stop_positive','trailing_stop_positive_offset','trailing_only_offset_is_reached'}
        if any(k not in allowed or getattr(strategy,k,None)!=v for k,v in values['trailing'].items()):
            raise RuntimeError('loaded_strategy_special_parameter_mismatch')
    if 'roi' in values:
        actual=getattr(strategy,'minimal_roi',{})
        try:valid={int(k):Decimal(str(v)) for k,v in actual.items()}=={int(k):Decimal(str(v)) for k,v in values['roi'].items()}
        except (ValueError,TypeError,InvalidOperation):valid=False
        if not valid:raise RuntimeError('loaded_strategy_special_parameter_mismatch')


def _cached_forecast(row, column):
    model = row.get("qf_frozen_model_version")
    if not isinstance(model, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,96}", model):
        return None
    try:
        prediction = float(row[column])
        ready = row.get("do_predict")
        if ready in (0, 1) and isfinite(prediction):
            return dict(model_version=model, target=column, prediction=prediction, do_predict=int(ready))
    except (KeyError, TypeError, ValueError, OverflowError):
        pass
    return None


def analysis_cursor(bot, pairs, *, forecast_capture=None):
    """Observe cached analysis; its dates, not process time, show freshness."""
    cursors = {}
    for pair in pairs:
        try:
            frame, analyzed_at = bot.dataprovider.get_analyzed_dataframe(pair, bot.strategy.timeframe)
            if frame is None or frame.empty:
                cursors[pair] = {"state": "EMPTY"}
                continue
            row = frame.iloc[-1]
            date = row["date"]
            if not isinstance(date, datetime) or date.tzinfo is None:
                raise ValueError("analysis_candle_date_unknown")
            cursors[pair] = {"state": "OBSERVED",
                "candle_open_at": date.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
                "cache_updated_at": analyzed_at.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
                    if isinstance(analyzed_at, datetime) and analyzed_at.tzinfo is not None else None,
                **{k: int(row[k] == 1) if k in row else None for k in ("enter_long", "enter_short")}}
            status = row.get("qf_commission_quote_status")
            if isinstance(status, str) and status:
                cursors[pair]["commission_signal_suppression"] = (
                    status if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,63}", status) else "UNKNOWN")
            if forecast_capture is not None:
                column, observations = forecast_capture
                observations[pair] = _cached_forecast(row, column)
        except Exception as exc:
            cursors[pair] = {"state": "UNKNOWN", "error": type(exc).__name__}
    return {"state": "CACHED_AFTER_PROCESS", "timeframe": bot.strategy.timeframe, "pairs": cursors}




def entry_observation_reason(value):
    # Caller-provided detail may come from the exchange. Keep only the reason code.
    code = value.partition(":")[0] if isinstance(value, str) else ""
    if code == "PASS" or re.fullmatch(r"[a-z]+_[a-z0-9_]{1,100}|[A-Z]+(?:_[A-Z0-9]+){1,12}", code):
        return code
    return "UNKNOWN"


def _entry_gap(gaps, kind, reason):
    if gaps is not None:
        gaps[kind] = min(2**31 - 1, gaps.get(kind, 0) + 1)
        gaps.update(last_reason=reason, last_kind=kind, last_at=stamp())


def write_entry_observation(event, *, gaps=None, analysis_state=None):
    """Return True only for a complete local write and flush, never a trade ACK."""
    reason = "NO_RECEIVER"
    kind = "CALLBACK" if type(event) is dict and event.get("kind") == "CALLBACK" else "ANALYSIS"
    try:
        logger = logging.getLogger()
        for handler in logger.handlers:
            if (isinstance(handler, RotatingFileHandler) and handler.baseFilename == FREQTRADE_LOG
                    and handler.maxBytes > 0 and handler.backupCount > 0):
                reason = "FILTERED"
                if handler.level > logging.INFO:
                    break
                reason = "SAMPLE_UNAVAILABLE"
                # A stream may fail after making bytes visible. Bind repeated
                # observations to the original cache key, not the sampling time.
                if analysis_state is not None:
                    key = json.dumps([event["run_id"], event["pair"], analysis_state],
                                     sort_keys=True, allow_nan=False)
                    event = dict(event, analysis_key=hashlib.sha256(key.encode()).hexdigest())
                if gaps:
                    event = dict(event, prior_observation_gaps=dict(gaps))
                message = json.dumps(event, separators=(",", ":"), allow_nan=False)
                source = globals().get("__file__", "qf_runtime_bootstrap.py")
                record = logger.makeRecord("quant_fabric.entry", logging.INFO, source, 0,
                    "qf_entry_observation %s", (message,), None)
                reason = "FILTERED"
                filtered = handler.filter(record)
                if not filtered:
                    break
                if isinstance(filtered, logging.LogRecord):
                    record = filtered
                # Never wait for another logger or invoke emit()'s stderr fallback.
                reason = "BUSY"
                if not handler.lock.acquire(False):
                    break
                try:
                    reason = "WRITE_UNKNOWN"
                    if handler.shouldRollover(record):
                        handler.doRollover()
                    if handler.stream is None:
                        break
                    line = handler.format(record) + handler.terminator
                    if "qf_entry_observation " + message not in line:
                        reason = "FILTERED"
                        break
                    written = handler.stream.write(line)
                    handler.flush()
                    if written != len(line):
                        break
                finally:
                    handler.lock.release()
                if gaps:
                    gaps.clear()
                return True
    except Exception:
        pass  # Do not copy private exceptions or raw events to diagnostics.
    _entry_gap(gaps, kind, reason)


def install_entry_book_observer(exchange, entry_book_scope, *, clock=stamp):
    """Copy only the book the pinned SDK actually uses to price this callback."""
    def capture(pair, side, order_book, name, price_side, order_book_top):
        rate = original(pair, side, order_book, name, price_side, order_book_top)
        active = entry_book_scope.get()
        if active is None or active[0] != pair or side != "entry":
            return rate
        samples = active[1]
        if len(samples) >= 2:
            return rate
        sample = None
        try:
            reported_pair = order_book.get("symbol")
            bid, ask, selected = (str(value) for value in (
                order_book["bids"][0][0], order_book["asks"][0][0], rate))
            if (reported_pair in (None, pair) and price_side in ("bid", "ask")
                    and order_book_top == 1 and all(len(value) <= 64 for value in (bid, ask, selected))):
                left, right, quoted = (Decimal(value) for value in (bid, ask, selected))
                if (all(value.is_finite() for value in (left, right, quoted)) and 0 < left <= right
                        and quoted == (left if price_side == "bid" else right)):
                    sample = dict(status="OBSERVED", source="SDK_ENTRY_RATE_ORDER_BOOK",
                        observed_at=clock(), best_bid=bid, best_ask=ask,
                        pricing_side=price_side, level=1, quoted_rate=selected)
                    raw_time = order_book.get("timestamp")
                    if type(raw_time) is int and 0 < raw_time < 10_000_000_000_000:
                        sample["book_timestamp_ms"] = raw_time
        except Exception:
            sample = None  # Evidence failure leaves pricing and execution untouched.
        samples.append(sample)
        return rate

    try:
        original = getattr(exchange, "_get_rate_from_ob", None)
        if callable(original):
            exchange._get_rate_from_ob = capture
    except Exception:
        pass  # Unsupported SDKs continue without this observation.


def install_public_candle_hedge(exchange, pairs, signal_window_seconds, *, clock_ms=None, delay=3.5):
    """Bound redundant public reads within the existing one-hour candle refresh."""
    import asyncio
    import time
    from urllib.parse import parse_qs, urlsplit
    from freqtrade.enums import CandleType

    if type(signal_window_seconds) is not int or not 1 <= signal_window_seconds <= 120:
        return False
    api = exchange._api_async
    endpoint = api.urls["api"]["fapiPublic"].rstrip("/") + "/klines"
    original_fetch = api.fetch
    original_refresh = exchange.refresh_latest_ohlcv
    repeat = api.fapiPublicGetKlines
    candle_limit = exchange.ohlcv_candle_limit("1h", CandleType.FUTURES)
    if not callable(repeat) or type(candle_limit) is not int or candle_limit < 3:
        return False
    limit_parameter = [str(candle_limit)]
    symbols = {}
    for pair in pairs:
        market = api.markets.get(pair)
        if (market and market.get("linear") is True and market.get("swap") is True
                and market.get("settle") == "USDT" and market.get("id")):
            symbol = market["id"]
            symbols[symbol] = pair if symbol not in symbols else None
    if not any(symbols.values()):
        return False
    clock_ms = clock_ms or (lambda: time.time_ns() // 1_000_000)
    hour = 3_600_000
    refresh_clock = ContextVar("qf_candle_refresh_clock", default=None)
    current_boundary = -1
    retried = set()

    def refresh(pair_list, **kwargs):
        nonlocal current_boundary
        started = clock_ms()
        boundary = started - started % hour
        if boundary > current_boundary:
            current_boundary = boundary
            retried.clear()
        active = (kwargs.get("cache", True) and kwargs.get("since_ms") is None
                  and kwargs.get("drop_incomplete") is None and boundary == current_boundary
                  and started - boundary < signal_window_seconds * 1000)
        eligible = {pair for pair, timeframe, kind in pair_list
                    if timeframe == "1h" and kind == CandleType.FUTURES} if active else set()
        token = refresh_clock.set((started, boundary, eligible) if eligible else None)
        try:
            return original_refresh(pair_list, **kwargs)
        finally:
            refresh_clock.reset(token)

    def complete(rows, started, boundary, limit):
        if not isinstance(rows, list) or len(rows) != limit:
            return False
        timestamps = [row[0] for row in rows
                      if isinstance(row, list) and len(row) >= 6 and type(row[0]) is int]
        if len(timestamps) != limit or timestamps[-1] not in (boundary, boundary - hour):
            return False
        if (not all(later - earlier == hour for earlier, later in zip(timestamps, timestamps[1:]))
                or (timestamps[-1] != boundary
                    and not exchange._candle_is_final(timestamps[-1], "1h", boundary, started))):
            return False
        try:
            for row in rows:
                opening, high, low, closing, volume = map(float, row[1:6])
                if (not all(isfinite(value) for value in (opening, high, low, closing, volume))
                        or not 0 < low <= min(opening, closing) <= max(opening, closing) <= high
                        or volume < 0):
                    return False
        except (TypeError, ValueError, OverflowError):
            return False
        return True

    async def fetch(url, method="GET", headers=None, body=None):
        context = refresh_clock.get()
        query = None
        if (context is not None and method == "GET" and body is None
                and not {"authorization", "x-mbx-apikey"}.intersection(k.lower() for k in (headers or {}))
                and url.partition("?")[0] == endpoint and len(retried) < 3):
            try:
                query = parse_qs(urlsplit(url).query, strict_parsing=True, max_num_fields=3)
            except ValueError:
                pass
        if (query is None or set(query) != {"symbol", "interval", "limit"} or query["interval"] != ["1h"]
                or len(query["symbol"]) != 1 or query["limit"] != limit_parameter):
            return await original_fetch(url, method, headers, body)
        started, boundary, eligible = context
        symbol = query["symbol"][0]
        if symbols.get(symbol) not in eligible or symbol in retried:
            return await original_fetch(url, method, headers, body)

        first = asyncio.create_task(original_fetch(url, method, headers, body))
        tasks = [first]
        try:
            ready, _ = await asyncio.wait(tasks, timeout=delay)
            if (ready or len(retried) >= 3 or symbol in retried
                    or clock_ms() - boundary >= signal_window_seconds * 1000):
                return await first
            retried.add(symbol)
            # Re-enter CCXT's public route so the extra request pays its normal
            # weight. The claimed symbol prevents recursive hedging.
            try:
                second = asyncio.create_task(repeat(
                    {"symbol": symbol, "interval": "1h", "limit": candle_limit}))
            except Exception:
                return await first
            tasks.append(second)
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            if first in done:
                return await first
            try:
                faster = second.result()
                if complete(faster, started, boundary, candle_limit):
                    return faster
            except Exception:
                pass  # Failed optional read or validation preserves the primary.
            return await first
        finally:
            for task in tasks:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    # Resolve both instance stores before publishing either wrapper.
    exchange_attrs, api_attrs = vars(exchange), vars(api)
    exchange_attrs["refresh_latest_ohlcv"] = refresh
    api_attrs["fetch"] = fetch
    return True


def maybe_install_public_candle_hedge(exchange, config, pairs, ordinary, exchange_name, engine_version):
    if ordinary is None or exchange_name != "binance" or engine_version != "2026.11":
        return False
    try:
        import ccxt

        if ccxt.__version__ == "4.5.94" and config.get("timeframe") == "1h" and len(pairs) > 1:
            return install_public_candle_hedge(exchange, pairs, ordinary.account.cfg.get("signal_ttl_seconds"))
    except Exception:
        return False  # Optional public optimization must never prevent engine startup.
    return False


CLOSED_FLOW_STRATEGY = "QFNativeClosedFlow"


def signed_rule_history_requirements(ordinary):
    """Read literal warmups from the current verified rule publication."""
    import ast
    from executor.account_native_client import check_entry_control, read_fixed, h
    from executor.daily_probe_ctl import utc

    account = ordinary.account
    cached_key, cached_until, cached = None, None, {}

    def requirements():
        nonlocal cached_key, cached_until, cached
        try:
            now = utc(account.clock())
            control = read_fixed(account.guard.control, account.owner, 50_000)
            check_entry_control(account.binding, control, now=now)
            pin = control.get('live_rule_revision_sha256')
            exit_only = control.get('live_rule_exit_only_packages', [])
            if type(exit_only) is not list:
                return {}
            key = (pin, tuple(exit_only))
            if key == cached_key and now < cached_until:
                return dict(cached)
            revision = account._read_rule_revision(account.guard.control.parent, pin)
            eligible = [source for source in revision['rules'] if utc(source['source_at']) <= now
                        and (now < utc(source['expires_at']) or source['package_sha256'] in exit_only)]
            found = {}
            for source, files in account.verified_rule_members(eligible):
                if source['timeframe'] != '1h' or not set(source['pairs']) <= set(account.binding['pairs']):
                    continue
                tree = ast.parse(files['strategy.py'])
                classes = [node for node in tree.body if isinstance(node, ast.ClassDef)
                           and node.name == source['strategy_class']]
                if len(classes) != 1:
                    continue
                values = []
                for item in classes[0].body:
                    assigned = (isinstance(item, ast.Assign) and any(isinstance(target, ast.Name)
                                and target.id == 'startup_candle_count' for target in item.targets))
                    annotated = (isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name)
                                 and item.target.id == 'startup_candle_count')
                    if assigned or annotated:
                        try:
                            values.append(ast.literal_eval(item.value))
                        except (ValueError, TypeError):
                            values.append(None)
                if len(values) != 1 or type(values[0]) is not int or values[0] < 0:
                    continue
                for pair in source['pairs']:
                    found[pair] = max(found.get(pair, 0), values[0]+1)
            # A previous verified worker decision also records the SDK-loaded
            # warmup for non-literal or parameter-dependent strategies.  It is
            # usable only for the same writer, revision and exact source bytes.
            try:
                prior = read_fixed(account.guard.state / 'live_rule_decision.json', os.geteuid(), 4_000_000)
                body = {name:value for name,value in prior.items() if name != 'decision_sha256'}
                if (prior.get('decision_sha256') == h(body) and prior.get('revision_sha256') == pin
                        and prior.get('run_id') == account.binding['run_id']
                        and prior.get('writer_package_sha256') == account.binding['package_sha256']):
                    by_package = {source['package_sha256']:source for source in eligible}
                    for rule in prior.get('rules', []):
                        source = by_package.get(rule.get('package_sha256'))
                        evidence = rule.get('unavailable_evidence') or {}
                        startup = evidence.get('startup_candle_count')
                        unavailable = (rule.get('data_unavailable') == 'CANDLE_HISTORY_UNAVAILABLE'
                                       and type(startup) is int and startup >= 0
                                       and type(evidence.get('rows')) is int and 0 < evidence['rows'] <= startup)
                        frozen_rows = rule.get('frozen_market_rows')
                        extended = (rule.get('used_extended_history') is True
                                    and type(frozen_rows) is int and frozen_rows > 1)
                        if (source is None or not (unavailable or extended)
                                or rule.get('source_sha256') != source['strategy_sha256']
                                or rule.get('params_sha256') != source['params_sha256']
                                or rule.get('config_sha256') != source['config_fragment_sha256']):
                            continue
                        required = max(startup+1 if unavailable else 0, frozen_rows if extended else 0)
                        for pair in source['pairs']:
                            if pair in account.binding['pairs'] and source['timeframe'] == '1h':
                                found[pair] = max(found.get(pair, 0), required)
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                pass
            if read_fixed(account.guard.control, account.owner, 50_000) != control:
                return {}
            active_expiries = [utc(source['expires_at']) for source in eligible if now < utc(source['expires_at'])]
            future_starts = [utc(source['source_at']) for source in revision['rules'] if now < utc(source['source_at'])]
            cached_until = min([now + timedelta(seconds=30), *active_expiries, *future_starts])
            cached_key, cached = key, found
            return dict(found)
        except (OSError, ValueError, KeyError, TypeError, AttributeError, SyntaxError):
            return {}  # Optional public backfill must not block the original feed.

    return requirements


def bind_closed_flow(bot, binding, config, engine_version, *, clock_ms=None, rule_inputs=False,
                     history_plan=None, history_prefetch=None, history_state_dir=None):
    native = binding["strategy_class"] == CLOSED_FLOW_STRATEGY
    if not native and not rule_inputs:
        return False
    import ccxt
    import time

    from executor.account_native_ordinary import _observe_closed_flow, ClosedHistoryPrefetch

    attach = getattr(bot.strategy, "bind_closed_market", None)
    compatible = (engine_version == "2026.11" and ccxt.__version__ == "4.5.94"
                  and config.get("timeframe") == "1h" and config["exchange"].get("name") == "binance")
    if native and (not compatible or not callable(attach)
                   or getattr(bot.strategy, "process_only_new_candles", None) is not False):
        raise RuntimeError("closed_flow_runtime")
    if not compatible:
        return False
    scope = binding.get("account_gate_scope") or {}
    clock = clock_ms or (lambda: time.time_ns() // 1_000_000)
    created_prefetch = False
    if rule_inputs and history_prefetch is None and callable(history_plan):
        from freqtrade.enums import CandleType
        markets = {pair:(bot.exchange._api_async.markets.get(pair) or {}).get('id') for pair in binding['pairs']}
        limit = bot.exchange.ohlcv_candle_limit('1h',CandleType.FUTURES)
        history_prefetch = ClosedHistoryPrefetch(markets,limit,clock,history_plan, state_dir=history_state_dir)
        created_prefetch = True
    try:
        snapshot, candle_snapshot, panel_snapshot, history_snapshot = _observe_closed_flow(
            bot.exchange, binding["pairs"], scope.get("signal_ttl_seconds"), clock, capture_candles=rule_inputs,
            history_prefetch=history_prefetch)
    except (AttributeError, RuntimeError):
        if native:
            raise
        return False
    if rule_inputs:
        bot._qf_closed_flow_snapshot = snapshot
        bot._qf_closed_candle_snapshot = candle_snapshot
        bot._qf_closed_panel_snapshot = panel_snapshot
        bot._qf_closed_history_snapshot = history_snapshot
        if created_prefetch:
            bot._qf_closed_history_prefetch = history_prefetch
            cleanup = getattr(bot, 'cleanup', None)
            if callable(cleanup):
                def cleanup_with_prefetch(*args, **kwargs):
                    history_prefetch.stop()
                    return cleanup(*args, **kwargs)
                bot.cleanup = cleanup_with_prefetch
            history_prefetch.start()
    if native:
        attach(snapshot)
    return native


def observed_entry_rate(exchange, pair, is_short, price, observed, entry_book_scope):
    if observed is None:
        return price if price is not None else exchange.get_rate(pair, side="entry", is_short=is_short, refresh=True)
    observed["entry_rate_book"] = {"status": "EVIDENCE_GAP"}
    if price is not None:
        return price
    samples = []
    token = entry_book_scope.set((pair, samples))
    try:
        rate = exchange.get_rate(pair, side="entry", is_short=is_short, refresh=True)
    finally:
        entry_book_scope.reset(token)
    if (len(samples) == 1 and samples[0] is not None and type(rate) in (float, int, str)
            and samples[0]["quoted_rate"] == str(rate)):
        observed["entry_rate_book"] = samples[0]
    return rate


def install_current_commission_reader(strategy,guard,*,clock=None):
    """Only the signed opt-in: refresh costs at the original callback, not exits."""
    from copy import deepcopy
    from types import MethodType
    from executor import account_native_client as client
    if guard.binding.get('execution_commission_read') is None:return False
    from executor.current_commission import REGISTERED_RULE_FEES, check_quote, read_policy
    policy=read_policy(guard.binding['execution_commission_read'])
    registered = policy['mode'] == REGISTERED_RULE_FEES
    client.need(type(getattr(guard, 'control_owner', None)) is int, 'account_commission_strategy_reader')
    if registered:
        proof = guard.binding.get('live_entry_admission', {})
        client.need(proof.get('original_sha256') == policy['plan_sha256']
                    and proof.get('registered_rule', {}).get('end') == policy['plan_valid_until']
                    and guard.binding['strategy_class'] == type(strategy).__name__,
                    'account_commission_strategy_reader')
    else:
        client.need(all(type(getattr(strategy,k,None)) is dict for k in
                    ('model_exports','commission_observations','model_valid_until'))
            and {p:strategy.model_valid_until.get(p) for p in guard.binding['pairs']} == policy['model_valid_until'],
            'account_commission_strategy_reader')
        models=deepcopy(strategy.model_exports);limits=deepcopy(strategy.model_valid_until)
        costs=deepcopy(strategy.commission_observations)
    original=strategy.populate_entry_trend
    original_analysis=getattr(strategy,'_analyze_ticker_internal',None)
    pending_quotes={}
    clock=clock or(lambda:datetime.now(timezone.utc))

    def slot_identity(self,frame,metadata):
        from freqtrade.exchange import timeframe_to_seconds
        closed=frame.iloc[-1]['date'].to_pydatetime()+timedelta(seconds=timeframe_to_seconds(self.timeframe))
        return metadata['pair'],closed.isoformat().replace('+00:00','Z')

    def read_control():
        control=client.read_fixed(guard.control,guard.control_owner,50_000)
        client.check_entry_control(guard.binding,control,now=clock())
        return control

    def read_quote(control,pair,signal):
        quote=dict(control.get('commission_quotes',{})[pair],decided_at=clock().isoformat().replace('+00:00','Z'))
        check_quote(guard.binding,quote,pair,signal,now=clock())
        return quote

    def suppress(frame,status):
        result=frame.copy();result['enter_long']=0;result['enter_short']=0
        result['qf_commission_quote_json']='';result['qf_commission_quote_status']=status
        return result

    def populate(self,frame,metadata):
        prior=self.commission_observations
        try:
            client.need(self.model_exports==models and self.model_valid_until==limits,
                        'account_commission_checkpoint_changed')
            if frame.empty:return original(frame,metadata)
            pair,signal=slot_identity(self,frame,metadata)
            control=read_control()
            available=control.get('commission_quotes',{})
            if type(available) is dict and pair in policy['model_valid_until'] and pair not in available:
                if frame.iloc[-1].get('do_predict')==1:
                    pending_quotes[pair]=signal
                return suppress(frame,'commission_quote_missing')
            quote=read_quote(control,pair,signal)
            updated=deepcopy(costs);row=updated[pair]['60']
            row.update(observed_at=quote['observed_at'],valid_until=quote['valid_until'],
                       source_ref='CURRENT_ACCOUNT_COMMISSION#'+quote['source_sha256'])
            for side in ('long','short'):
                row[side].update(entry_fee_rate=float(quote['fee_rate']),exit_fee_rate=float(quote['fee_rate']))
            self.commission_observations=updated
            result=original(frame,metadata)
            check_quote(guard.binding,quote,pair,signal,now=clock())
            client.need(self.model_exports==models and self.model_valid_until==limits,
                        'account_commission_checkpoint_changed')
            result['qf_commission_quote_json']=''
            result['qf_commission_quote_status']=''
            last = result.iloc[-1]
            context = last.get('qf_frozen_signal_context')
            if (last.get('enter_long',0)==1 or last.get('enter_short',0)==1
                    or (type(context) is str and context)):
                result.loc[result.index[-1],'qf_commission_quote_json']=client.encoded(quote)
            return result
        except (OSError,ValueError,KeyError,TypeError,AttributeError,ArithmeticError) as exc:
            return suppress(frame,type(exc).__name__)
        finally:self.commission_observations=prior

    def populate_rule(self, frame, metadata):
        result = original(frame, metadata)
        if result.empty:
            return result
        result['qf_commission_quote_json'] = ''
        result['qf_commission_quote_status'] = ''
        at = result.index[-1]
        try:
            pair, signal = slot_identity(self, result, metadata)
            control = read_control()
            if pair not in control.get('commission_quotes', {}):
                if result.at[at, 'enter_long'] == 1:
                    pending_quotes[pair] = signal
                raise ValueError('commission_quote_missing')
            quote = read_quote(control, pair, signal)
            result.at[at, 'qf_commission_quote_json'] = client.encoded(quote)
        except (OSError, ValueError, KeyError, TypeError, AttributeError, ArithmeticError) as exc:
            result.at[at, 'enter_long'] = 0
            result.at[at, 'qf_commission_quote_status'] = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
        return result

    def retry_pair(self,frame,metadata):
        if frame.empty or not pending_quotes:return None
        try:
            pair,signal=slot_identity(self,frame,metadata)
            if pending_quotes.get(pair)!=signal:
                pending_quotes.pop(pair,None)
                return None
            if guard.allow(now=clock())[0]:
                read_quote(read_control(),pair,signal)
                return pair
        except (OSError,ValueError,KeyError,TypeError,AttributeError,ArithmeticError):
            pass
        return None

    def analyze(self,frame,metadata):
        pair=retry_pair(self,frame,metadata)
        if pair is None:return original_analysis(frame,metadata)
        # The first callback emitted no entry. Refresh the SDK cache once when
        # the exact same candle's original fee evidence becomes usable.
        previous=self.process_only_new_candles
        self.process_only_new_candles=False
        try:return original_analysis(frame,metadata)
        finally:
            self.process_only_new_candles=previous
            pending_quotes.pop(pair,None)

    strategy.populate_entry_trend=MethodType(populate_rule if registered else populate,strategy)
    if callable(original_analysis):
        strategy._analyze_ticker_internal=MethodType(analyze,strategy)
    return True


SIGNED_RETIREMENT_EXIT_REASON = 'qf_signed_retirement'


def signed_retirement_ready(bot, trade, guard):
    plan = guard.active_retirement()
    if plan is None or trade.has_open_orders or trade.has_open_sl_orders:
        return None
    try:
        with closing(sqlite3.connect(bot._qf_live_wire.db.as_uri() + '?mode=ro', uri=True, timeout=.2)) as connection:
            pending = connection.execute("SELECT 1 FROM live_wire_v1 WHERE state NOT IN ('ADOPTED','ADOPTED_NO_ORDER') LIMIT 1").fetchone()
    except sqlite3.Error:
        return None
    return plan if pending is None else None


def install_signed_retirement(bot, guard):
    """Add a close-only reason to the existing Freqtrade trade handling."""
    from freqtrade.enums import ExitCheckTuple, ExitType

    original = bot.strategy.should_exit

    def should_exit(trade, *args, **kwargs):
        exits = original(trade, *args, **kwargs)
        if signed_retirement_ready(bot, trade, guard) is None:
            return exits
        return [*exits, ExitCheckTuple(exit_type=ExitType.FORCE_EXIT, exit_reason=SIGNED_RETIREMENT_EXIT_REASON)]

    bot.strategy.should_exit = should_exit


def execute_native_exit(bot, trade, limit, exit_check, guard, daily, original_exit, **kwargs):
    from freqtrade.exchange import timeframe_to_seconds

    original_context = guard.context.get()
    if (original_context and original_context.get('trade') is trade
            and 'live_target_order' in original_context):
        return original_exit(bot, trade, limit, exit_check, **kwargs)

    wire = getattr(bot, '_qf_live_wire', None)
    exit_kind = getattr(getattr(exit_check,'exit_type',None),'value',None)
    if (wire is not None
            and exit_kind in ('roi','exit_signal','custom_exit','partial_exit')
            and wire.owns_target_trade(trade)):
        return False

    frame, _ = bot.dataprovider.get_analyzed_dataframe(trade.pair, bot.strategy.timeframe)
    signal_at = ((frame.iloc[-1]['date'].to_pydatetime() + timedelta(seconds=timeframe_to_seconds(bot.strategy.timeframe))).isoformat().replace('+00:00', 'Z')
                 if frame is not None and not frame.empty else 'UNKNOWN')
    context = {'signal_at': signal_at, 'kind': 'EXIT', 'trade': trade, 'trade_id': getattr(trade, 'id', None),
               'pair': trade.pair, 'exchange': bot.exchange,
               'daily_request_id': daily.journal.context.get() if daily is not None else None}
    if getattr(exit_check, 'exit_reason', None) == SIGNED_RETIREMENT_EXIT_REASON:
        from freqtrade.enums import ExitType

        if exit_check.exit_type == ExitType.FORCE_EXIT:
            plan = signed_retirement_ready(bot, trade, guard)
            if plan is None:
                return False
            context['retirement_sha256'] = plan['retirement_sha256']
            kwargs['ordertype'] = plan['order_type']
    token = guard.context.set(context)
    try:
        return original_exit(bot, trade, limit, exit_check, **kwargs)
    finally:
        guard.context.reset(token)


def verify_evaluated_rule_source(member, strategy, *, input_root):
    source = loaded_strategy_source(member, strategy, input_root=input_root)
    if member['params_mode'] == 'SOURCE_FROZEN_METADATA':
        # Root already validated the signed source-frozen metadata against the code.
        member = dict(member, params_mode='DEFAULTS')
    verify_loaded_parameters(dict(member, freqtrade_version_required='2026.11'),
                             strategy, source, input_root=input_root)


def observe_live_rule_inputs(ordinary, bot=None, evaluator=None):
    """Verify published bytes under the original lease, then evaluate outside SQLite."""
    pin, receipt = None, None
    try:
        from executor.account_native_client import h, read_fixed

        account = ordinary.account
        control = read_fixed(account.guard.control, account.owner, 50_000)
        pin = control.get('live_rule_revision_sha256')
        if pin is None:
            return None
        with ordinary.tx() as connection:
            revision, members = account.iter_live_rule_payloads(connection)
            if h(revision) != pin:
                raise ValueError('live_rule_publication_changed_during_read')
            sources = [source for source, _ in members]
            packages = [source['package_sha256'] for source in sources]
            receipt = {'state': 'VERIFIED_INPUTS', 'revision': revision['revision'],
                       'revision_sha256': pin, 'eligible_count': len(packages),
                       'eligible_packages_sha256': h(packages)}
        if evaluator is not None:
            receipt['decision'] = evaluator.evaluate(bot, revision, pin, sources)
        return receipt
    except Exception as error:
        code = error.args[0] if isinstance(error, ValueError) and error.args else None
        reason = (code if type(code) is str and re.fullmatch(r'live_rule_[a-z_]{1,80}', code)
                  else type(error).__name__)
        if receipt is not None:
            return dict(receipt, decision={'state': 'SIGNALS_UNAVAILABLE', 'reason': reason})
        return {'state': 'INPUTS_UNAVAILABLE', 'revision_sha256': pin, 'reason': reason}


def history_prefetch_status(bot):
    """Read optional prefetch diagnostics without changing native execution."""
    try:
        prefetch = getattr(bot, '_qf_closed_history_prefetch', None)
        if prefetch is None:
            return None
        value = prefetch.status()
        if (type(value) is not dict or value.get('state') not in
                ('CLEAR', 'RATE_LIMITED', 'UNKNOWN_PENDING', 'STATUS_UNAVAILABLE', 'UNCONFIGURED')):
            return {'state':'STATUS_UNAVAILABLE'}
        return value
    except Exception:
        return {'state':'STATUS_UNAVAILABLE'}


def install_hooks(binding, guard, daily=None, ordinary=None, *, paper_stage=None):
    """Fixed official engine hooks; the Mini paper worker has its own private paths."""
    from executor import position_policy
    from executor.position_policy import is_dynamic, frozen_stake, native_plan
    liquidation_refusal_type = getattr(position_policy, 'LiquidationStopRefusal', ())
    botref=[None]
    import freqtrade
    mini_paper = paper_stage is not None
    if mini_paper:
        runtime_identity = verify_engine_runtime(binding, mini_paper=True)
    elif getattr(guard, 'maintenance', None) is not None:
        runtime_identity = verify_engine_runtime(binding, maintenance=guard.maintenance)
    else:
        runtime_identity = verify_engine_runtime(binding)
    if mini_paper:
        from executor.account_native_client import h
        from executor.account_native_ordinary import OrdinaryAccount
        from producer.nr_paper_process import plan_before_entry
        from producer.nr_paper_runtime import read_native_stage
        if (type(paper_stage) is not dict or h(paper_stage) != binding.get('paper_stage_sha256')
                or paper_stage['run_id'] != binding['run_id']
                or paper_stage['package_sha256'] != binding['package_sha256']):
            raise RuntimeError('mini_paper_stage_binding')
        input_root = Path(paper_stage['input_dir'])
        base = input_root.parent
        state_root = base / 'state'
        if (input_root != input_root.resolve() or input_root.name != 'input'
                or base.name != binding['package_sha256'] or Path(guard.state) != state_root
                or Path(guard.control) != base / 'control/entry_gate.json'
                or type(ordinary) is not OrdinaryAccount or ordinary.guard is not guard
                or ordinary.binding != binding or daily is not None):
            raise RuntimeError('mini_paper_private_writer_binding')
        staged = read_native_stage(base.parent, run_id=binding['run_id'], package_sha256=binding['package_sha256'],
                                   prepared_sha256=paper_stage['prepared_sha256'],
                                   public_config_sha256=paper_stage['public_config_sha256'])
        if staged != paper_stage:
            raise RuntimeError('mini_paper_stage_binding')
    else:
        input_root, state_root = Path('/input'), Path('/state')
    live_rule_reader = (binding['mode'] == 'LIVE' and ordinary is not None
                        and getattr(guard, 'maintenance', None) is None
                        and callable(getattr(getattr(ordinary, 'account', None), 'iter_live_rule_payloads', None)))
    rule_evaluator = None
    if live_rule_reader:
        from executor.account_native_ordinary import LiveRuleEvaluator, enter_published_target, reduce_published_target
        rule_evaluator = LiveRuleEvaluator(ordinary, verify_evaluated_rule_source, process_ticks=process_start_ticks)
    from freqtrade.freqtradebot import FreqtradeBot
    from freqtrade.exchange import Exchange, timeframe_to_seconds
    from freqtrade.enums import State
    from freqtrade.exceptions import DependencyException
    if daily is not None and ordinary is not None:
        if daily.account.cfg != ordinary.account.cfg:
            raise RuntimeError('single_original_entry_mode_required')

    original_init = FreqtradeBot.__init__
    original_entry = FreqtradeBot.execute_entry
    original_process = FreqtradeBot.process
    original_price = FreqtradeBot.get_valid_enter_price_and_stake
    original_order = Exchange.create_order
    original_exit = FreqtradeBot.execute_trade_exit
    account = ordinary.account if ordinary is not None else getattr(daily, 'account', None)
    if account is not None:guard.control_owner=account.owner
    cancel_hooks = {}
    model_hooks = {}
    if account is not None:
        from executor.account_native_client import install_cancel_terminal_hooks
        cancel_hooks = install_cancel_terminal_hooks(Exchange, account)
        if account.cfg.get('terminal_model_delete_v2') is True:
            from freqtrade.persistence import Trade
            from executor.account_native_client import install_model_delete_terminal_hooks
            model_hooks=install_model_delete_terminal_hooks(FreqtradeBot,Trade,account)
    if list(inspect.signature(original_order).parameters) != [
            "self", "pair", "ordertype", "side", "amount", "rate", "leverage",
            "time_in_force", "reduceOnly", "initial_order"]:
        raise RuntimeError("create_order_signature_changed")

    def init(bot, config):
        from executor.execution_environment import unlimited_open_trades
        live=execution_environment(binding)=='LIVE'
        credentials=config.get('exchange',{})
        if mini_paper:
            native_db, user_data = state_root / 'trades.dryrun.sqlite', state_root / 'user_data'
            if (config.get('dry_run') is not True or config.get('db_url') != 'sqlite:///' + str(native_db)
                    or str(config.get('user_data_dir')) != str(user_data)
                    or native_db.resolve() != native_db or user_data.resolve() != user_data
                    or any(credentials.get(k) for k in ('apiKey','privateKey','walletAddress','ccxt_config',
                                                       'ccxt_sync_config','ccxt_async_config'))
                    or any(config.get(k, {}).get('enabled') for k in ('api_server','telegram'))):
                raise RuntimeError('mini_paper_keyless_private_database_required')
        if (not exchange_mode_matches(binding,config)
                or (not(credentials.get('key') and credentials.get('secret')) if live else
                    any(credentials.get(k)for k in('key','secret','password','uid')))):
            raise RuntimeError("keyless_dryrun_required")
        original_init(bot, config)
        if not unlimited_open_trades(config.get('max_open_trades')):
            raise RuntimeError('native_loaded_unlimited_positions_required')
        if live and (config.get('trading_mode')!='futures' or config.get('margin_mode')!='isolated'
                or config.get('stake_currency')!='USDT'
                or (not is_dynamic(binding) and Decimal(str(config.get('stake_amount'))) !=20)
                or config.get('position_adjustment_enable')is not False
                or config.get('order_types',{}).get('stoploss_on_exchange')is not False):
            raise RuntimeError('live_loaded_financial_boundary')
        if is_dynamic(binding):
            policy=binding['account_gate_scope']['account_policy']
            if ('available_capital'in config or config.get('stake_amount')!=float(policy['engine_stake_seed'])
                    or config.get('tradable_balance_ratio')!=1):raise RuntimeError('dynamic_loaded_policy_mismatch')
            bot.strategy.custom_stake_amount=lambda **kwargs:frozen_stake(guard.context,kwargs.get('proposed_stake'))
            bot.strategy.leverage=lambda **kwargs:float((guard.context.get()or {}).get('position_plan',{}).get('leverage',1))
        if getattr(bot.exchange.create_order, "__func__", None) is not order:
            raise RuntimeError("uncovered_exchange_order_override")
        if any(getattr(getattr(bot.exchange, name), '__func__', None) is not hook
               for name, hook in cancel_hooks.items()):
            raise RuntimeError('uncovered_exchange_cancel_override')
        if model_hooks:
            from freqtrade.persistence import Trade
            if (getattr(bot.handle_cancel_enter,'__func__',None) is not model_hooks['handle_cancel_enter']
                    or Trade.delete is not model_hooks['Trade.delete']):
                raise RuntimeError('uncovered_native_model_delete_override')
        source = loaded_strategy_source(binding, bot.strategy, input_root=input_root)
        verify_loaded_parameters(binding, bot.strategy, source, input_root=input_root)
        if mini_paper and binding.get('paper_commission') is not None:
            from producer.nr_paper_fees import PaperFees
            PaperFees(binding, paper_stage).install(bot)
        commission_reader=install_current_commission_reader(bot.strategy,guard) if ordinary is not None else False
        if binding.get('execution_commission_read') is not None and not commission_reader:
            raise RuntimeError('runtime_commission_reader_not_installed')
        if config["exchange"].get("pair_whitelist") != binding["pairs"]:
            raise RuntimeError("loaded_pairs_mismatch")
        for name, expected in (("config.json", binding["config_sha256"]),
                               ("strategies/strategy.py", binding["strategy_sha256"])):
            if hashlib.sha256((input_root / name).read_bytes()).hexdigest() != expected:
                raise RuntimeError("input_source_hash_mismatch")
        bot._qf_guard = guard
        bot._qf_binding=binding;botref[0]=bot
        if live:
            from executor.live_orders_v1 import WireJournal
            retirement_mode = (guard.maintenance is not None
                               and guard.maintenance.get('schema') == LIVE_RETIREMENT_RUNTIME_SCHEMA)
            if retirement_mode:
                bot._qf_live_wire=WireJournal(guard.db,binding,bot.exchange._api,entries_disabled=True)
            else:
                bot._qf_live_wire=WireJournal(guard.db,binding,bot.exchange._api)
            bot._qf_live_wire.install()
            install_signed_retirement(bot, guard)
        if observe_entries:
            install_entry_book_observer(bot.exchange, entry_book_scope)
        candle_hedge = live and maybe_install_public_candle_hedge(
            bot.exchange, config, binding["pairs"], ordinary, credentials.get("name"), freqtrade.__version__)
        history_requirements = (signed_rule_history_requirements(ordinary)
                                if live_rule_reader and ordinary is not None else None)
        history_plan = None
        if history_requirements is not None:
            def history_plan():
                from executor.account_native_client import read_fixed
                try:
                    account = ordinary.account
                    before = read_fixed(account.guard.control,account.owner,50_000)
                    requirements = history_requirements()
                    after = read_fixed(account.guard.control,account.owner,50_000)
                    pin = before.get('live_rule_revision_sha256')
                    if pin is not None and pin == after.get('live_rule_revision_sha256'):
                        return pin, requirements
                except (OSError,ValueError,KeyError,TypeError,AttributeError):
                    pass
                return None
        closed_flow = bind_closed_flow(bot, binding, config, freqtrade.__version__, rule_inputs=live_rule_reader,
                                       history_plan=history_plan,
                                       history_state_dir=ordinary.account.guard.state if history_plan else None)
        receipt = {"schema_version": 1, "package_sha256": binding["package_sha256"],
                   "run_id": binding["run_id"], "strategy_class": binding["strategy_class"],
                   "strategy_sha256": binding["strategy_sha256"], "params_sha256": binding["params_sha256"],
                   "params_mode": binding["params_mode"], "freqtrade_version": freqtrade.__version__,
                   "pid": os.getpid(), "process_start_ticks": process_start_ticks(),
                   "started_at": stamp(), "dry_run": not live,
                   "pairs": list(config['exchange']['pair_whitelist']), "max_open_trades": -1,
                   "stake_amount": str(config['stake_amount']),
                   "capital_usdt": str(config.get('available_capital',config.get('dry_run_wallet'))),
                   "exchange_credentials_present":live, "os_isolation": "EXTERNAL_PROOF_REQUIRED"}
        receipt.update(runtime_identity)
        if mini_paper and binding.get('paper_commission') is not None:
            receipt['paper_commission_sha256'] = h(binding['paper_commission'])
            if 'paper_rule' in binding:
                if (bot._qf_paper_fees.policy != binding['paper_rule_commission']
                        or bot.strategy.timeframe != binding['paper_rule']['registered_rule']['settings']['timeframe']
                        or set(bot.strategy._pairs) != set(binding['pairs'])):
                    raise RuntimeError('loaded_paper_rule_mismatch')
                receipt['paper_rule_sha256'] = h(binding['paper_rule'])
                receipt['paper_rule_commission_sha256'] = h(bot._qf_paper_fees.policy)
        if candle_hedge:receipt["public_candle_hedge_v1"]=True
        if closed_flow:receipt["public_closed_flow_v1"]=True
        if commission_reader:receipt['runtime_current_commission_v1']=True
        if model_hooks:
            receipt['model_delete_terminal_v2']={'sdk_sha256':model_hooks['sdk_sha256']}
        if daily is not None:
            daily.attach_bot(bot)
            from executor.position_policy import RULE_PROBE
            if (binding['mode'] == 'LIVE'
                    and binding.get('account_gate_scope', {}).get('account_policy', {}).get('algorithm') == RULE_PROBE):
                confirm = bot.strategy.confirm_trade_entry
                bot.strategy.confirm_trade_entry = lambda **kwargs: daily.confirm_registered_entry(confirm, **kwargs)
            receipt['daily_config_sha256'] = daily.journal.config_sha256
            receipt['daily_support_sha256'] = binding['daily_support_sha256']
            if daily.account is not None:
                receipt['account_gate_config_sha256'] = binding['account_gate_config_sha256']
                receipt['account_gate_source_commit'] = binding['account_gate_scope']['source_commit']
        if ordinary is not None:
            receipt['account_gate_config_sha256'] = binding['account_gate_config_sha256']
            receipt['account_gate_source_commit'] = binding['account_gate_scope']['source_commit']
            receipt['daily_support_sha256'] = binding['daily_support_sha256']
            receipt['account_execution_role'] = binding['account_execution_role']
        if live_rule_reader:
            receipt['live_rule_input_reader_v1'] = True
            receipt['live_target_native_permit_v1'] = True
            receipt['live_rule_native_validation_v1'] = True
            receipt['live_rule_timed_exit_v1'] = True
        if getattr(guard,'net_worker_sha256',None):
            receipt['live_net_worker_sha256'] = guard.net_worker_sha256
        if 'account_execution_role' in binding:
            receipt['account_execution_role'] = binding['account_execution_role']
        atomic(state_root / "loaded_runtime.json", receipt)

    observe_entries = binding["mode"] == "LIVE" and ordinary is not None and is_dynamic(binding)
    forecast_column = None
    if observe_entries:
        scope = binding.get("account_gate_scope", {})
        policy = scope.get("account_policy") if isinstance(scope, dict) else None
        if isinstance(policy, dict) and policy.get("algorithm") == "FORECAST_HORIZON_EXPOSURE_V1":
            column = policy.get("prediction_column")
            if isinstance(column, str) and column:
                forecast_column = column
    pending_observations = ContextVar("qf_entry_observations", default=None)
    entry_book_scope = ContextVar("qf_entry_rate_order_book", default=None)
    last_analysis = {}
    observation_gaps = {}

    def flush_entry_observations(cursor, attempts, allowed, reason, forecasts):
        for event in attempts:
            # A callback is evidence of one attempt. Never queue or repeat it.
            write_entry_observation(event, gaps=observation_gaps)
        try:
            if cursor.get("state") != "CACHED_AFTER_PROCESS":
                return
            at = datetime.now(timezone.utc)
            interval = timedelta(seconds=timeframe_to_seconds(cursor["timeframe"]))
            gate_reason = entry_observation_reason(reason)
            for pair, row in cursor["pairs"].items():
                if row["state"] != "OBSERVED":
                    continue
                closed = parsed(row["candle_open_at"]) + interval
                if closed > at:
                    continue
                signal_at = closed.isoformat().replace("+00:00", "Z")
                suppression = row.get("commission_signal_suppression")
                forecast = forecasts.get(pair)
                state = (signal_at, row["enter_long"], row["enter_short"], suppression, allowed, gate_reason, forecast)
                if last_analysis.get(pair) == state:
                    continue
                event = dict(kind="ANALYSIS", run_id=binding["run_id"], pair=pair,
                    at=at.isoformat().replace("+00:00", "Z"), signal_at=signal_at,
                    cache_updated_at=row["cache_updated_at"],
                    enter_long=row["enter_long"], enter_short=row["enter_short"],
                    commission_signal_suppression=suppression,
                    gate_before_process=allowed, gate_reason=gate_reason,
                    **({"forecast": forecast} if forecast is not None else {}))
                if write_entry_observation(event, gaps=observation_gaps, analysis_state=state) is True:
                    last_analysis[pair] = state
        except Exception:
            _entry_gap(observation_gaps, "ANALYSIS", "SAMPLE_UNAVAILABLE")

    def process(bot):
        allowed, reason = guard.allow()
        recovered = False
        if binding['mode']=='LIVE':
            try:
                account=ordinary.account if ordinary is not None else daily.account
                pending=bot._qf_live_wire.recover(bot,guard,account)
                recovered = not pending
                if pending:allowed,reason=False,'live_order_recovery_pending'
            except Exception as exc:
                allowed,reason=False,'live_order_recovery_'+type(exc).__name__
                atomic(state_root / 'live_recovery.json',{'state':'UNKNOWN_NO_RESUBMIT','reason':reason,'at':stamp()})
        if ordinary is not None:
            try:ordinary.expire_precreate()
            except Exception:
                allowed,reason=False,'account_precreate_recovery_unavailable'
        if daily is not None:
            daily.entry_block_reason = None if allowed else reason
        # PAUSED continues order management/exits in official 2026.9 process().
        bot.state = State.RUNNING if allowed and (daily is None or ordinary is not None) else State.PAUSED
        cursor = {"state": "PROCESS_FAILED"}
        attempts = [] if observe_entries else None
        forecasts = {}
        rule_inputs = None
        target_receipt = None
        observation_token = pending_observations.set(attempts)
        try:
            result = original_process(bot)
            try:
                capture = (forecast_column, forecasts) if forecast_column is not None else None
                cursor = analysis_cursor(bot, binding["pairs"], forecast_capture=capture)
            except Exception as exc:
                cursor = {"state": "CURSOR_UNAVAILABLE", "error": type(exc).__name__}
            if daily is not None:
                try:
                    value = daily.step()
                    atomic(state_root / 'daily_runtime.json', {'at':stamp(),'run_id':binding['run_id'],
                           'daily_config_sha256':daily.journal.config_sha256,'result':value,'live':binding['mode']=='LIVE'})
                except Exception as e:
                    # Existing native management already ran. A daily fault is
                    # a closed entry path, never permission to replay an intent.
                    daily.controller.disable()
                    reason_code = 'ValueError' if isinstance(e, liquidation_refusal_type) else type(e).__name__
                    atomic(state_root / 'daily_runtime.json', {'at':stamp(),'run_id':binding['run_id'],
                           'status':'UNKNOWN_NO_RESUBMIT','reason':reason_code,'live':binding['mode']=='LIVE'})
            if live_rule_reader:
                rule_inputs = observe_live_rule_inputs(ordinary, bot, rule_evaluator)
                if recovered:
                    if rule_inputs and rule_inputs.get('state') == 'VERIFIED_INPUTS' and rule_evaluator is not None:
                        priced = rule_evaluator._price_net_target(bot, None, timed_revision=rule_inputs['revision_sha256'])
                        if priced is not None:
                            rule_inputs['native_timed_target_pricing'] = priced
                    target_receipt = reduce_published_target(bot, guard, ordinary, rule_inputs)
                    if target_receipt is None:
                        target_receipt = enter_published_target(bot, guard, ordinary, rule_inputs)
            return result
        finally:
            pending_observations.reset(observation_token)
            heartbeat = {"at": stamp(), "run_id": binding["run_id"],
                   "process_start_ticks": process_start_ticks(),
                   "new_entries_allowed": allowed, "reason": reason, "pid": os.getpid(),
                   "analysis_cursor": cursor}
            if rule_inputs is not None:
                heartbeat['live_rule_inputs'] = rule_inputs
            if target_receipt is not None:
                heartbeat['live_target_reduction'] = target_receipt
            prefetch_status = history_prefetch_status(bot)
            if prefetch_status is not None:
                heartbeat['history_prefetch'] = prefetch_status
            # Previous flush only. Publish before attempting any new log IO.
            if attempts is not None and observation_gaps:
                heartbeat["entry_observation_gaps"] = dict(observation_gaps)
            atomic(state_root / "guardian_heartbeat.json", heartbeat)
            if attempts is not None:
                flush_entry_observations(cursor, attempts, allowed, reason, forecasts)

    def enter(bot, pair, stake_amount, price=None, **kw):
        context = guard.context.get() or {}
        if context.get('kind') == 'ENTRY' and context.get('live_target_order') is not None:
            return original_entry(bot, pair, stake_amount, price, **kw)
        if live_rule_reader and ordinary.net_only():
            return False
        daily_request = daily.journal.context.get() if daily is not None else None
        if daily_request is None and ordinary is not None and daily is not None and not daily.ordinary_entry_allowed():
            return False
        if daily_request is not None:
            signal_at = daily.writer._cycle(daily_request)['slot']
        else:
            frame, _ = bot.dataprovider.get_analyzed_dataframe(pair, bot.strategy.timeframe)
            if frame is None or frame.empty:
                return False
            last = frame.iloc[-1]["date"]
            signal_at = (last.to_pydatetime() + timedelta(seconds=timeframe_to_seconds(bot.strategy.timeframe))).isoformat().replace("+00:00", "Z")
        direction="short" if kw.get("is_short") else "long"
        observed = None
        attempts = pending_observations.get()
        if attempts is not None and daily_request is None:
            observed = dict(kind="CALLBACK", run_id=binding["run_id"], pair=pair, signal_at=signal_at,
                direction=direction, at=stamp(), outcome="INCOMPLETE")
            attempts.append(observed)
        client=None
        order_plan=None
        position_plan=None
        if ordinary is not None and daily_request is None:
            plan={}
            try:
                entry_extra={}
                commission_quote=guard.commission_quote_for(pair,signal_at,frame.iloc[-1].get('qf_commission_quote_json'))
                if commission_quote is not None:
                    entry_extra['commission_quote']=commission_quote
                    if observed is not None:
                        observed["commission_checked_at"] = stamp()
                elif observed is not None:
                    observed["commission_quote"] = "ABSENT"
                if is_dynamic(binding):
                    rate=observed_entry_rate(bot.exchange,pair,bool(kw.get('is_short')),price,
                        observed,entry_book_scope)
                    if observed is not None:
                        observed["price_ready_at"] = stamp()
                    frozen=ordinary.frozen_request(pair,signal_at,direction)
                    if frozen and frozen['phase']!='REQUESTED':
                        if observed is not None:
                            observed.update(outcome="SKIPPED", reason="original_signal_already_attempted_or_closed",
                                outcome_at=stamp())
                        return False
                    if frozen:
                        order_plan=frozen['body']['order_plan']
                        position_plan=frozen['body']['position_plan']
                        if mini_paper and binding.get('paper_commission') is not None:
                            bot._qf_paper_fees.check_plan_source(position_plan, pair)
                    elif mini_paper:
                        if (commission_quote is not None or kw.get('ordertype') not in
                                (None, bot.strategy.order_types['entry'])):
                            raise ValueError('mini_paper_entry_plan_mismatch')
                        order_plan, position_plan = plan_before_entry(bot, binding, paper_stage, pair, rate, direction)
                    else:
                        order_plan,position_plan=native_plan(bot,binding,read_json(guard.control),
                            pair,rate,direction,kw.get('ordertype')or bot.strategy.order_types['entry'],
                            **({'fee_rate':commission_quote['fee_rate']}if commission_quote is not None else{}))
                    if order_plan['ordertype']=='limit':rate=Decimal(order_plan['price'])
                    current=Decimal(order_plan['amount'])*Decimal(str(rate))
                    if observed is not None:
                        observed["plan_checked_at"] = stamp()
                        observed["plan_source"] = "FROZEN" if frozen else "NEW"
                    if current>Decimal(order_plan['notional']):
                        if observed is not None:
                            observed.update(outcome="SKIPPED", reason="CURRENT_COST_ABOVE_FROZEN", outcome_at=stamp())
                        atomic(state_root / 'last_entry_attempt.json',dict(run_id=binding['run_id'],pair=pair,
                            signal_at=signal_at,at=stamp(),state='WAIT_FROZEN_PLAN',reason='CURRENT_COST_ABOVE_FROZEN'))
                        return False  # Keep REQUESTED/body/permit/signal untouched.
                    allowed,key,client=ordinary.begin_entry(pair,signal_at,direction,
                        notional=order_plan['notional'],fee_rate=order_plan['fee_rate'],
                        order_plan=order_plan,position_plan=position_plan,**entry_extra)
                    stake_amount=float(current/Decimal(position_plan['leverage']));price=float(rate)
                    kw['leverage_']=float(position_plan['leverage'])
                elif 'target_order_notional' in binding['account_gate_scope']:
                    from executor.daily_probe_ctl import minimum_order
                    rate=price if price is not None else bot.exchange.get_rate(pair,side='entry',
                        is_short=bool(kw.get('is_short')),refresh=True)
                    frozen=ordinary.frozen_request(pair,signal_at,direction)
                    if frozen and frozen['phase']!='REQUESTED':return False
                    prior=frozen['body'] if frozen else None
                    ordertype=kw.get('ordertype') or bot.strategy.order_types['entry']
                    fee=max(Decimal(0),*(Decimal(str(bot.exchange.get_fee(symbol=pair,
                        taker_or_maker=kind))) for kind in ('maker','taker')))
                    if not fee.is_finite() or not 0<=fee<=1:raise ValueError('entry_fee_unknown')
                    order_plan=prior.get('order_plan') if prior else None
                    if order_plan is not None:
                        if order_plan['ordertype']!=ordertype:raise ValueError('frozen_order_type_changed')
                        current=Decimal(order_plan['amount'])*Decimal(str(rate))
                        minimum=bot.exchange.get_min_pair_stake_amount(pair,float(rate),bot.strategy.stoploss,1.0) if ordertype=='market' else None
                        if (fee>Decimal(order_plan['fee_rate']) or ordertype=='market' and
                            (minimum is None or current<Decimal(str(minimum)) or
                             not Decimal(binding['account_gate_scope']['target_order_notional'])<=current<=Decimal(order_plan['notional']))):
                            atomic(state_root / 'last_entry_attempt.json',dict(run_id=binding['run_id'],pair=pair,
                                signal_at=signal_at,at=stamp(),state='WAIT_FROZEN_PLAN',reason='CURRENT_COST_OUTSIDE_FROZEN_OR_NATIVE_MIN'))
                            return False  # Same REQUESTED identity; no signals/CREATE consumption.
                        if ordertype=='limit':rate=Decimal(order_plan['price'])
                        plan=dict(amount=order_plan['amount'],notional=order_plan['notional'])
                    else:
                        market=bot.exchange.markets[pair]
                        if not market.get('active') or not market.get('linear') or Decimal(str(market.get('contractSize')))!=1:
                            raise ValueError('market_not_active_linear_base_quantity')
                        minimum=bot.exchange.get_min_pair_stake_amount(pair,float(rate),bot.strategy.stoploss,1.0)
                        if minimum is None:raise ValueError('exchange_minimum_unknown')
                        plan=minimum_order(rate,market['info']['filters']+
                            [{'filterType':'MIN_NOTIONAL','notional':str(minimum)}],500,1,
                            bot.wallets.get_available_stake_amount(),
                            target_notional=binding['account_gate_scope']['target_order_notional'])
                        if prior and (Decimal(plan['notional'])>Decimal(prior['notional']) or
                                      ('fee_rate' in prior and fee>Decimal(prior['fee_rate']))):return False
                        if not prior:
                            order_plan=dict(amount=plan['amount'],price=str(rate),notional=plan['notional'],
                                fee_rate=str(fee),ordertype=ordertype)
                    allowed,key,client=ordinary.begin_entry(pair,signal_at,direction,
                        notional=plan['notional'],fee_rate=order_plan['fee_rate'] if order_plan else str(fee),
                        order_plan=order_plan,**entry_extra)
                    stake_amount=float(Decimal(plan['amount'])*Decimal(str(rate)));price=float(rate)
                else:allowed,key,client=ordinary.begin_entry(pair,signal_at,direction,**entry_extra)
            except Exception as exc:
                from executor.daily_probe_ctl import Blocked
                reason = (str(exc) if isinstance(exc,Blocked) or (isinstance(exc,ValueError)
                    and re.fullmatch(r'dynamic_[a-z0-9_]{1,100}|commission_quote_expired', str(exc)))
                    else type(exc).__name__)
                if observed is not None:
                    code = "UNKNOWN"
                    if isinstance(exc, Blocked) or (isinstance(exc, ValueError)
                            and re.fullmatch(r"(?:dynamic|commission)_[a-z0-9_]{1,100}", str(exc))):
                        code = entry_observation_reason(str(exc))
                    liquidation_refusal = isinstance(exc, liquidation_refusal_type)
                    observed.update(outcome="SKIPPED", reason=code,
                        error_kind="ValueError" if liquidation_refusal else type(exc).__name__, outcome_at=stamp())
                    if liquidation_refusal and all(value is None or (type(value) is str and len(value) <= 64)
                            for value in exc.observation.values()):
                        observed['liquidation_refusal'] = exc.observation
                atomic(state_root / 'last_entry_attempt.json',dict(run_id=binding['run_id'],pair=pair,
                    signal_at=signal_at,at=stamp(),state='SKIPPED',reason=reason))
                return False  # Original exits continue; no signal is fabricated.
        else:
            allowed,key=guard.reserve_signal(pair,signal_at,direction)
            client=daily_request
        if observed is not None:
            observed.update(permit_checked_at=stamp(), outcome="PERMITTED" if allowed else "NOT_PERMITTED")
            if not allowed:
                observed["reason"] = entry_observation_reason(key)
        if not allowed:
            return False
        atomic(state_root / "last_entry_attempt.json", {"run_id": binding["run_id"], "pair": pair,
               "signal_at": signal_at, "signal_key": key, "at": stamp()})
        context={"signal_at":signal_at,"kind":"ENTRY","client_id":client}
        if order_plan is not None:context['order_plan']=order_plan
        if position_plan is not None:context['position_plan']=position_plan
        if daily_request is not None:
            context['daily_request_id'] = daily_request
            with closing(sqlite3.connect(guard.db)) as c, c:
                row=daily.account.row(c,daily_request) if daily.account is not None else None
            if row and row['body'].get('order_plan') is not None:
                context['order_plan']=row['body']['order_plan']
                if row['body'].get('position_plan') is not None:context['position_plan']=row['body']['position_plan']
        if binding['mode']=='LIVE':context['enter_tag']=kw.get('enter_tag')
        token = guard.context.set(context)
        try:
            result = original_entry(bot, pair, stake_amount, price, **kw)
            if observed is not None:
                observed.update(outcome="ORIGINAL_ENTRY_RETURNED", outcome_at=stamp(),
                    original_entry_result=result if isinstance(result, bool) else None)
            return result
        except Exception as exc:
            if observed is not None:
                observed.update(outcome="ORIGINAL_ENTRY_ERROR", outcome_at=stamp(), error_kind=type(exc).__name__)
            raise
        finally:
            try:
                if ordinary is not None and daily_request is None:ordinary.finish_entry(client)
            finally:guard.context.reset(token)

    def exit_trade(bot, trade, limit, exit_check, **kw):
        return execute_native_exit(bot, trade, limit, exit_check, guard, daily, original_exit, **kw)

    def price(bot, *args, **kw):
        rate, stake, leverage = original_price(bot, *args, **kw)
        if is_dynamic(binding):
            context=guard.context.get()or{}
            plan=context.get('position_plan')
            if not plan:return rate,0.0,leverage
            if (Decimal(str(leverage))!=Decimal(plan['leverage'])
                    or stake>float(plan['margin'])):return rate,0.0,leverage
            return rate,stake,leverage
        leverage = 1.0
        # Original exchange min-stake validation preceded clamping; a lower
        # notional can be refused by native order validation, never raised here.
        return rate, min(float(stake), 50.0), leverage

    def order(exchange, **kw):
        daily_request = daily.journal.context.get() if daily is not None else None
        if not exchange_mode_matches(binding,exchange._config):
            raise DependencyException("live_path_forbidden")
        # Validate the same exchange-precision quantity that create_order sends.
        # Native stake/rate division can otherwise add a binary float ULP.
        context=guard.context.get() or {}
        frozen=context.get('order_plan') if context.get('kind')=='ENTRY' and not kw.get('reduceOnly') else None
        if frozen is not None:
            # Only replace the exact native stake/rate division, not a strategy's smaller order.
            expected=float(Decimal(frozen['amount'])*Decimal(str(kw['rate']))/Decimal(str(kw['leverage'])))/float(kw['rate'])*float(kw['leverage'])
            if kw['amount']!=expected:raise DependencyException('qf_frozen_plan_native_amount_changed')
            kw['amount']=float(frozen['amount'])
        kw['amount'] = exchange.amount_to_precision(kw['pair'], kw['amount'])
        target_order = context.get('live_target_order')
        if target_order is not None and (
                kw['pair'] != target_order['pair'] or kw['ordertype'] != target_order['order_type']
                or kw['side'] != target_order['side'] or kw.get('reduceOnly') is not target_order['reduce_only']
                or Decimal(str(kw['amount'])) != Decimal(target_order['amount'])
                or Decimal(str(kw['rate'])) != Decimal(target_order['rate'])
                or Decimal(str(kw['leverage'])) != Decimal(target_order['leverage'])):
            raise DependencyException('qf_live_target_native_order_changed')
        if target_order is not None and target_order['order_type'] == 'limit':
            from executor.account_native_ordinary import verify_target_limit
            owner = botref[0]
            if owner is None or owner.exchange is not exchange:
                raise DependencyException('live_original_bot_required')
            try:
                verify_target_limit(owner, target_order, context.get('position_plan'))
            except ValueError as exc:
                raise DependencyException(str(exc)) from exc
        allowed, reason = guard.validate_order(kw, exchange=exchange)
        if not allowed:
            raise DependencyException("qf_guard:" + reason)
        if not is_dynamic(binding) and binding['mode']=='LIVE' and ordinary is not None and daily_request is None and kw.get('reduceOnly')is not True:
            market=exchange._api.market(kw['pair'])
            minimum=market.get('limits',{}).get('cost',{}).get('min')
            if minimum is None or Decimal(str(minimum))>50:
                raise DependencyException('qf_skip_exchange_min_above_target_or_unknown')
        if kw.get("reduceOnly") is not True:
            from freqtrade.persistence import Trade
            opened = Trade.get_open_trades()
            proposed = Decimal(str(kw["amount"])) * Decimal(str(kw["rate"]))
            margin = sum((Decimal(str(t.stake_amount)) for t in opened), Decimal(0))
            same = sum((Decimal(str(t.amount)) * Decimal(str(t.open_rate)) for t in opened if t.pair == kw["pair"]), Decimal(0))
            authorized_add = (target_order is not None and target_order['action'] == 'ADD'
                              and [trade for trade in opened if trade.pair == kw['pair']] == [context['trade']])
            if (not is_dynamic(binding) and margin + proposed / Decimal(str(kw["leverage"])) > 500) or (same > 0 and not authorized_add):
                raise DependencyException("qf_guard:aggregate_position_limit")
        client=None
        if ordinary is not None and daily_request is None and kw.get('reduceOnly') is not True:
            scope = binding.get('account_gate_scope', {})
            if target_order is None and scope.get('entry_sizing') == position_policy.MINIMUM_ENTRY_SIZING:
                owner = botref[0]
                if owner is None or owner.exchange is not exchange:
                    raise DependencyException('qf_minimum_original_bot_required')
                try:
                    position_policy.check_minimum_at_submit(owner, scope['account_policy'], kw)
                except ValueError as exc:
                    raise DependencyException(str(exc)) from exc
            try:
                if mini_paper and binding.get('paper_commission') is not None:
                    botref[0]._qf_paper_fees.check_plan_source(context['position_plan'], kw['pair'])
                client=ordinary.before_create(kw)
            except Exception as exc:raise DependencyException('qf_account:'+type(exc).__name__) from None
        try:
            if binding['mode']=='LIVE':
                from executor.live_orders_v1 import seed_for
                owner=botref[0]
                if owner is None or owner.exchange is not exchange:raise DependencyException('live_original_bot_required')
                wire_client,seed=seed_for(owner,kw,guard.context.get())
                with owner._qf_live_wire.operation(wire_client,seed):result=original_order(exchange,**kw)
            else:result = original_order(exchange, **kw)
            guard.note_order(kw, result)
            if client is not None:ordinary.returned(client,result)
            return result
        except Exception as error:
            if binding['mode']=='LIVE':
                from executor.live_orders_v1 import WireError,WireRejected
                if isinstance(error,WireRejected):
                    if client is not None:ordinary.account.rejected(client)
                    raise DependencyException('qf_live_confirmed_no_order')from None
                if isinstance(error,WireError):
                    if client is not None:ordinary.unknown(client)
                    from freqtrade.exceptions import TemporaryError
                    raise TemporaryError('qf_live_order_unknown_wait_reconcile')from None
            if client is not None:ordinary.unknown(client)
            raise

    FreqtradeBot.__init__, FreqtradeBot.process = init, process
    FreqtradeBot.execute_entry, FreqtradeBot.get_valid_enter_price_and_stake = enter, price
    FreqtradeBot.execute_trade_exit = exit_trade
    Exchange.create_order = order






def native_support(binding, *, maintenance=None, guard=None):
    """Check only fixed trusted code; no strategy import or state mutation."""
    import stat
    control_owner = native_control_owner()
    support = Path('/input/qf_daily_support')
    manifest = dict(binding['daily_support_sha256'])
    overlay = Path('/qf-live-net-worker.json')
    if overlay.exists():
        info = overlay.lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink!=1 or info.st_uid!=control_owner
                or info.st_mode&0o022 or not 0<info.st_size<=4000):
            raise RuntimeError('native_live_net_worker_overlay_changed')
        raw = overlay.read_bytes()
        net = json.loads(raw)
        if (len(raw)!=info.st_size or maintenance is not None or guard is None or binding['mode']!='LIVE'
                or net.get('binding_sha256') != hashlib.sha256(Path('/input/binding.json').read_bytes()).hexdigest()
                or set(net['support_sha256']) != set(LIVE_NET_WORKER_OVERLAY_FILES)
                or not net['support_sha256'].keys() <= manifest.keys()):
            raise RuntimeError('native_live_net_worker_overlay_changed')
        manifest.update(net['support_sha256'])
        guard.net_worker_sha256 = hashlib.sha256(raw).hexdigest()
    if maintenance is not None and maintenance.get('schema') == LIVE_RETIREMENT_RUNTIME_SCHEMA:
        if 'executor/live_orders_v1.py' not in manifest:
            raise RuntimeError('native_live_retirement_original_wire_missing')
        manifest['executor/live_orders_v1.py'] = maintenance['wire_sha256']
    expected = {'executor/__init__.py','executor/daily_probe_ctl.py',
                'executor/daily_native_intents.py','executor/daily_native_bridge.py',
                'qf_daily_readonly_support.py'}
    if 'account_gate_scope' in binding:
        expected.add('executor/account_native_client.py')
        if binding['account_gate_scope'].get('adapter_status')in('TEST_NATIVE_SHARED_BRIDGE_V2','LIVE_NATIVE_SHARED_BRIDGE_V1'):
            expected.add('executor/account_native_ordinary.py')
        if 'executor/execution_environment.py'in manifest:
            expected.add('executor/execution_environment.py')
        if 'executor/position_policy.py' in manifest:
            expected.add('executor/position_policy.py')
        if binding.get('execution_commission_read') is not None:
            expected.add('executor/current_commission.py')
        if binding['mode']=='LIVE':
            expected|={'executor/live_credentials_v1.py','executor/live_orders_v1.py'}
    if type(manifest) is not dict or set(manifest) != expected:
        raise RuntimeError('daily_support_manifest_required')
    for relative,digest in manifest.items():
        path = support / relative
        st = path.lstat()
        if (path.resolve() != path or not stat.S_ISREG(st.st_mode) or st.st_uid != control_owner
                or st.st_nlink != 1 or st.st_mode & 0o022
                or st.st_size > (200_000 if relative == 'executor/account_native_ordinary.py' else 100_000)
                or hashlib.sha256(path.read_bytes()).hexdigest() != digest):
            raise RuntimeError('daily_support_source_changed')
    return support, control_owner


def main():
    # Singleton lock persists for the entire worker lifetime, including restart.
    Path("/state/user_data").mkdir(exist_ok=True)
    lock = open("/state/worker.lock", "a")
    fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    binding = read_json("/input/binding.json")
    maintenance = live_maintenance_binding(binding)
    guard = EntryGuard(binding, "/control/entry_gate.json", "/state", maintenance=maintenance)
    daily,ordinary = None,None
    if 'daily_config_sha256' in binding or 'account_gate_scope' in binding:
        # This opt-in requires a newly reviewed prepared run. Never inject it
        # into the healthy current A1 run or alter a producer's signed bytes.
        import sys
        support,control_owner = native_support(binding, maintenance=maintenance, guard=guard)
        sys.path.insert(0,str(support))
        from executor.daily_native_bridge import prepare_test_bridge, install_before_original_hooks, install_after_original_hooks
        from freqtrade.freqtradebot import FreqtradeBot
        from freqtrade.exchange import Exchange
        from freqtrade.exceptions import DependencyException
        if 'daily_config_sha256' in binding:
            daily = prepare_test_bridge(binding,guard,lock,control_owner=control_owner)
            install_before_original_hooks(daily,Exchange,FreqtradeBot)
        if binding.get('account_gate_scope',{}).get('entry_mode') == 'STRATEGY':
            from executor.account_native_ordinary import prepare_ordinary_bridge
            ordinary=prepare_ordinary_bridge(binding,guard,lock,control_owner=control_owner)
    install_hooks(binding, guard, daily=daily, ordinary=ordinary)
    if daily is not None:
        install_after_original_hooks(daily,FreqtradeBot,blocked_error=DependencyException)
    from freqtrade.main import main as official_main
    args=["trade", "--config", "/input/config.json"]
    if binding['mode']=='DRYRUN':args.insert(1,'--dry-run')
    else:
        import sys
        from executor.live_credentials_v1 import parse,protect_logging
        values=parse(sys.stdin.buffer.read(16385))
        sys.stdin.close()
        protect_logging(values)
        # Official 2026.10 returns immediately on config '-'; it does not
        # merge stdin with any earlier --config file. Send the full config.
        sys.stdin=live_config_stream(values)
        args.extend(['--config','-'])
    args.extend([
        "--userdir", "/state/user_data", "--strategy-path", "/input/strategies",
        "--strategy", binding["strategy_class"], "--db-url", "sqlite:////state/"+('trades.live.sqlite' if binding['mode']=='LIVE'else'trades.dryrun.sqlite'),
        "--logfile", FREQTRADE_LOG])
    official_main(args)


if __name__ == "__main__":
    main()
