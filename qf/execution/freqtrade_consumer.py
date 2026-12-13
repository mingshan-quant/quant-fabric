"""Candidate package preparation/receipt binding; no container or strategy runs here.

Only the existing signed Intake ledger is an input. A launch plan is not an
isolation receipt. TEST and Owner-authorized LIVE retain separate run and state
namespaces; LIVE starts only through the protected Owner-operated switch.
"""
from __future__ import annotations

from dataclasses import dataclass
from contextlib import closing
from datetime import datetime, timezone
import ast
import json
import os
from pathlib import Path
import re
import sqlite3
import stat

from producer.contract_v1 import (ContractError, canonical, identity_hash, sha256,
                                  strict_json, utc, validate_manifest, verify)
from executor.intake_v1 import unpack, validate_contents, _json_data
from executor.live_first_entry_v1 import (DEVELOPMENT, DEVELOPMENT_DIAGNOSTIC_MAX, EVALUATED_MINIMUM,
                                          HISTORICAL_FREEZE, HOLDOUT, PROBE, RENEWAL,
                                          R1314_TRAINER_OBSERVATION, LiveEntryReceiptPending,
                                          holdout_registration, is_forward_checkpoint, probe_plan, protected_first_entry,
                                          rolling_checkpoint_identity, verified_holdout_decision,
                                          verify_holdout_registration, verify_probe_paper_engine)
from executor.source_frozen_parameters import (MODE as FROZEN_MODE, KEYS as FROZEN_KEYS,
                                               projection, FrozenMetadataError)

HEX = re.compile(r"[0-9a-f]{64}\Z")
CLASS = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,95}\Z")
IMAGE = re.compile(r"[a-z0-9][a-z0-9./_-]*@sha256:[0-9a-f]{64}\Z")
NETWORK = "qf-thin-paper-egress"
UID = 65532


class _ClosingConnection(sqlite3.Connection):
    def __exit__(self, *args):
        try:
            return super().__exit__(*args)
        finally:
            self.close()


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode()


def _policy_strategy(source, strategy_class, scope, *, fragment=None, evidence=None):
    """Verify the declared contract of the selected policy before native strategy loading."""
    policy = scope.get('account_policy', {})
    from executor.position_policy import MINIMUM_ENTRY_SIZING, RULE_PROBE
    if policy.get('algorithm') == RULE_PROBE:
        from executor.live_first_entry_v1 import signed_return_contract
        if (scope.get('environment') != 'LIVE' or scope.get('entry_sizing') != MINIMUM_ENTRY_SIZING
                or sha256(source) != policy['rule_probe']['strategy_sha256']
                or not isinstance(fragment, dict) or fragment.get('leverage_max') != 'EXCHANGE'
                or not isinstance(evidence, dict) or evidence.get('qualification') != PROBE
                or evidence.get('formal_qualification') != 'NOT_GRANTED'):
            raise ContractError('native_rule_probe_strategy_mismatch')
        frozen, settings = signed_return_contract(source, strategy_class)
        try:
            signed = evidence['execution_probe']
            if (fragment['pairs'] != sorted(frozen['parents']) or fragment['timeframe'] != settings['timeframe']
                    or frozen['prereg_sha256'] != evidence['forward_refs']['prereg_ref']['sha256']
                    or frozen['origin_trial_record_id'] != signed['origin_trial_record_id']
                    or frozen['experiment_id'] != signed['experiment_id']):
                raise ValueError('rule scope')
        except (KeyError, TypeError, ValueError) as error:
            raise ContractError('native_rule_probe_strategy_mismatch') from error
        return
    if policy.get('algorithm') != 'FORECAST_HORIZON_EXPOSURE_V1':
        return
    try:
        classes = [n for n in ast.parse(source).body
                   if isinstance(n, ast.ClassDef) and n.name == strategy_class]
        body = classes[0].body if len(classes) == 1 else []
        def writes_horizon(target):
            return any(isinstance(n, ast.Name) and n.id == 'trade_horizon'
                       and isinstance(n.ctx, (ast.Store, ast.Del)) for n in ast.walk(target))
        declarations = [(n.value, n.targets if isinstance(n, ast.Assign) else [n.target])
                        for n in body if isinstance(n, (ast.Assign, ast.AnnAssign))]
        if any(writes_horizon(t) and not isinstance(t, ast.Name) for _, targets in declarations for t in targets):
            raise ValueError('unsupported horizon assignment target')
        values = [ast.literal_eval(value) for value, targets in declarations
                  if any(writes_horizon(t) for t in targets)]
        if any((isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.name == 'trade_horizon')
               or (isinstance(n, ast.AugAssign) and writes_horizon(n.target))
               or (isinstance(n, ast.Delete) and any(writes_horizon(t) for t in n.targets))
               for n in body):
            values = []
    except (SyntaxError, ValueError, TypeError):
        values = []
    if (len(values) != 1 or type(values[0]) is not int
            or values[0] != policy['horizon_minutes']):
        raise ContractError('native_forecast_policy_strategy_mismatch')


def _current_commission_policy(manifest, files, scope, *, existing=False):
    """Signed opt-in, not an expiry extension or a trust of worker input."""
    value = _json_data(files['evidence.json']).get('execution_commission_read')
    from executor.position_policy import RULE_PROBE, is_dynamic
    registered = scope.get('account_policy', {}).get('algorithm') == RULE_PROBE
    if value is None:
        if registered and not existing:
            raise ContractError('native_rule_commission_read_required')
        return None
    if not is_dynamic(scope):
        raise ContractError('native_current_commission_dynamic_required')
    from executor.current_commission import REGISTERED_RULE_FEES, read_policy
    try:
        value = read_policy(value, producer=manifest['producer_id'],
            scope=[scope[k] for k in ('environment', 'exchange', 'account_id')],
            pairs=_json_data(files['config_fragment.json'])['pairs'])
        if registered or value['mode'] == REGISTERED_RULE_FEES:
            if (not registered or value['mode'] != REGISTERED_RULE_FEES or scope.get('entry_sizing') != 'VENUE_MINIMUM'
                    or value['plan_sha256'] != scope['account_policy']['rule_probe']['plan_sha256']):
                raise ValueError('unbound rule fee policy')
            return value
        constants = {}
        for node in ast.parse(files['strategy.py']).body:
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                name = node.targets[0].id
                if name in ('EXECUTION_COMMISSION_READ', 'MODEL_VALID_UNTIL'):
                    if name in constants:raise ValueError('duplicate declaration')
                    constants[name] = ast.literal_eval(node.value)
        if (constants.get('EXECUTION_COMMISSION_READ') != value
                or type(constants.get('MODEL_VALID_UNTIL')) is not dict
                or {p:constants['MODEL_VALID_UNTIL'].get(p) for p in value['model_valid_until']} != value['model_valid_until']
                or utc(manifest['expires_at']) > min(utc(x) for x in value['model_valid_until'].values())):
            raise ValueError('policy and model deadline')
    except (KeyError, ValueError, TypeError, SyntaxError):
        raise ContractError('native_current_commission_policy_binding') from None
    return value


def _directory(path):
    p = Path(path).absolute()
    if p.exists() and (p.is_symlink() or p.resolve() != p):
        raise ContractError("consumer_directory_symlink")
    p.mkdir(parents=True, exist_ok=True, mode=0o700)
    if p.resolve() != p:
        raise ContractError("consumer_directory_symlink")
    return p


def _write(path, raw, mode=0o444):
    # Exclusive file creation: never overwrite a prior run's inputs or DB.
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    with os.fdopen(fd, "wb") as f:
        # The service's private umask must not hide trusted read-only inputs
        # from the sandbox UID. Only this exclusively created inode changes.
        os.fchmod(f.fileno(), mode)
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())


def parameter_mode(raw, strategy_class, strategy_source=None):
    """Do not reinterpret a producer's flat dict or silently skip parameters."""
    value = _json_data(raw)
    if value == {}:
        return "DEFAULTS"
    if type(value) is dict and (set(value) == FROZEN_KEYS or "param_id" in value):
        try:
            projection(raw, strategy_source, strategy_class)
        except FrozenMetadataError as e:
            raise ContractError("source_frozen_" + str(e)) from None
        return FROZEN_MODE
    if (type(value) is not dict or value.get("strategy_name") != strategy_class
            or type(value.get("params")) is not dict
            or set(value) - {"strategy_name", "params", "ft_stratparam_v", "export_time"}):
        raise ContractError("params_official_format_required")
    allowed = {"buy", "sell", "enter", "exit", "roi", "stoploss", "trailing",
               "max_open_trades", "protection"}
    if set(value["params"]) - allowed:
        raise ContractError("params_space_not_supported")
    if any(type(v) is not dict for v in value["params"].values()):
        raise ContractError("params_space_object_required")
    return "OFFICIAL_SIDECAR"


def config_for(fragment, execution_mode='DRYRUN', *, account_policy=None, simulation_wallet=None):
    """Authoritative keyless configuration, never an arbitrary producer config."""
    # validate_contents() has already checked exact fragment keys and values.
    if execution_mode not in ('DRYRUN','LIVE'):
        raise ContractError('consumer_execution_mode')
    result = {
        "dry_run": execution_mode=='DRYRUN', "dry_run_wallet": 500, "stake_currency": "USDT",
        "stake_amount": 20, "max_open_trades": -1, "tradable_balance_ratio": 1,
        "position_adjustment_enable": False,
        "trading_mode": "futures", "margin_mode": "isolated",
        "timeframe": fragment["timeframe"], "initial_state": "running",
        "cancel_open_orders_on_exit": True,
        "exchange": {"name": "binance", "key": "", "secret": "",
                     "pair_whitelist": fragment["pairs"], "pair_blacklist": []},
        "pairlists": [{"method": "StaticPairList"}],
        "entry_pricing": {"price_side": "same", "use_order_book": True,
                          "order_book_top": 1},
        "exit_pricing": {"price_side": "same", "use_order_book": True,
                         "order_book_top": 1},
        # Official configuration overrides strategy defaults; no keys here.
        "order_types": {"entry": "limit", "exit": "limit", "stoploss": "limit",
                        "stoploss_on_exchange": False,
                        "stoploss_on_exchange_interval": 60},
        "unfilledtimeout": {"entry": 1, "exit": 1, "unit": "minutes"},
        # Omit disabled optional services: the official schema requires credential/
        # listen fields whenever a partial block is present, even when disabled.
        "internals": {"process_throttle_secs": 5},
    }
    from executor.position_policy import is_dynamic,validate_policy
    dynamic=is_dynamic(account_policy)
    if fragment['leverage_max']=='EXCHANGE' and not dynamic:
        raise ContractError('exchange_leverage_dynamic_profile_required')
    if dynamic:
        validate_policy(account_policy)
        result.update(stake_amount=float(account_policy['engine_stake_seed']),amount_reserve_percent=0,liquidation_buffer=0)
        if execution_mode=='DRYRUN':
            if simulation_wallet is None:raise ContractError('simulation_wallet_source_required')
            result['dry_run_wallet']=float(simulation_wallet)
    if execution_mode=='LIVE':
        result.pop('dry_run_wallet')
        if not dynamic:result.update(available_capital=500)
        result['exchange'].update(enable_ws=False,ccxt_config={'maxRetriesOnFailure':0,
            'options':{'defaultType':'future','fetchMarkets':{'types':['linear']},
                       'adjustForTimeDifference':True,'recvWindow':5000,'maxRetriesOnFailure':0}})
    return result


@dataclass(frozen=True)
class Limits:
    image: str
    memory_bytes: int
    cpu_millis: int
    pids: int
    state_bytes: int
    # Hash of a protected local Main preflight, not a remotely supplied claim.
    local_preflight_sha256: str
    # Main's fixed protected runtime configuration, never package fields.
    python_entry: str
    readonly_runtime_mounts: tuple[tuple[str, str], ...]

    def validate(self):
        if not IMAGE.fullmatch(self.image) or not HEX.fullmatch(self.local_preflight_sha256):
            raise ContractError("pinned_runtime_preflight_required")
        if (not self.python_entry.startswith("/opt/quant-fabric/06_services/freqtrade/")
                or any(x in self.python_entry for x in ("..", "\n", "\r", ","))
                or not self.readonly_runtime_mounts):
            raise ContractError("fixed_local_runtime_required")
        for source, target in self.readonly_runtime_mounts:
            # Physical source paths and their minimum bind set are independently
            # verified by Main. Do not bind the service's shared parent or config.
            forbidden = ("/09_configs", "/.env", "/home", "/root", "/run", ".sock")
            if (not source.startswith("/") or source != target
                    or source.rstrip("/") in ("", "/opt", "/opt/quant-fabric", "/etc", "/usr", "/var", "/lib")
                    or any(x in source for x in ("..", "\n", "\r", ",") + forbidden)):
                raise ContractError("runtime_mount_boundary")
        if (type(self.memory_bytes) is not int or not 256_000_000 <= self.memory_bytes <= 1_500_000_000
                or type(self.cpu_millis) is not int or not 100 <= self.cpu_millis <= 2000
                or type(self.pids) is not int or not 16 <= self.pids <= 128
                or type(self.state_bytes) is not int or not 16_000_000 <= self.state_bytes <= 1_000_000_000):
            raise ContractError("finite_consumer_limits_required")


class Consumer:
    def __init__(self, intake, directory):
        self.intake = intake
        self.directory = _directory(directory)
        self.db = self.directory / "consumer.sqlite3"
        if self.db.is_symlink():
            raise ContractError("consumer_database_symlink")
        with self.connect() as c:
            c.executescript('''
                CREATE TABLE IF NOT EXISTS runs (
                    digest TEXT PRIMARY KEY, run_id TEXT UNIQUE NOT NULL,
                    status TEXT NOT NULL, prepared_at TEXT NOT NULL,
                    record BLOB NOT NULL);
                CREATE TABLE IF NOT EXISTS order_events (
                    event_id TEXT PRIMARY KEY, run_id TEXT NOT NULL,
                    body BLOB NOT NULL);
            ''')
        os.chmod(self.db, 0o600)

    def connect(self):
        return sqlite3.connect(self.db, timeout=5, factory=_ClosingConnection)

    def _verified_package(self, digest, manifest_at):
        with self.intake.connect() as ic:
            row = ic.execute('SELECT status,manifest,archive FROM packages WHERE digest=?', (digest,)).fetchone()
            if row is not None and row[2] == b'':
                from executor.rejected_retention_v1 import read_retired_payload
                row = (row[0], row[1], read_retired_payload(self.intake, ic, digest))
        if row is None or row[0] not in ('VERIFIED', 'DRYRUN'):
            raise ContractError('verified_package_required')
        manifest, files = unpack(row[2])
        validate_manifest(manifest, now=manifest_at)
        if canonical(manifest) != row[1] or identity_hash(manifest) != digest:
            raise ContractError('stored_manifest_binding')
        verify(manifest, self.intake.key(manifest['producer_id']))
        validate_contents(manifest, files)
        return manifest, files

    def live_entry_receipt_path(self, digest):
        return self.directory / 'live_entry_receipts' / (digest + '.json')

    def _receipt_directory(self, owner):
        directory = self.directory / 'live_entry_receipts'
        info = directory.lstat()
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid != owner
                or info.st_mode & 0o022 or directory.resolve() != directory):
            raise ContractError('live_entry_receipt_directory')
        return directory

    def live_entry_authorized(self, record, now):
        """Observe the existing authority without changing the selected run."""
        from executor.execution_environment import entry_deadline
        from executor.native_prepare_profile import protected

        try:
            from executor.position_policy import RULE_PROBE
            policy = record.get('account_gate_scope', {}).get('account_policy', {})
            if (now >= entry_deadline(record)
                    or (policy.get('algorithm') == RULE_PROBE and record.get('execution_commission_read') is None)):
                return False
            proof = record.get('live_entry_admission')
            if proof is None:
                return True  # The pre-existing, already-running release keeps its signed expiry.
            raw = protected(self.live_entry_receipt_path(record['package_sha256']),
                            owner=self.db.stat().st_uid, maximum=8192)
            if sha256(raw) != proof['receipt_sha256']:
                return False
            if proof['kind'] == PROBE:
                _, prereg, binding = self._probe_originals(proof['original_sha256'], now)
                saved = proof.get('probe_binding') or {}
                if 'paper_drawdown_policy_sha256' in saved:
                    pin = saved['paper_drawdown_policy_sha256']
                    self._check_return_probe_drawdown(record['account_gate_scope'], pin, prereg)
                    binding['paper_drawdown_policy_sha256'] = pin
                return binding == saved
            return True
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return False

    def _custodied_original(self, root, owner, pin, maximum, kind, suffix='.json'):
        from executor.native_prepare_profile import protected

        if type(pin) is not str or not HEX.fullmatch(pin):
            raise ContractError(kind + '_original_binding')
        boundary = root.lstat()
        if (not stat.S_ISDIR(boundary.st_mode) or boundary.st_uid != owner
                or boundary.st_mode & 0o022 or root.resolve() != root):
            raise ContractError(kind + '_original_directory')
        raw = protected(root / (pin + suffix), owner=owner, maximum=maximum)
        if sha256(raw) != pin:
            raise ContractError(kind + '_original_changed')
        return raw

    def _holdout_original(self, root, owner, pin, maximum):
        return self._custodied_original(root, owner, pin, maximum, 'live_holdout')

    def _probe_plan_sources(self, pin):
        """Authority is a separately provisioned Root record; a package or receipt cannot create it."""
        from executor.native_prepare_profile import protected

        owner = self.db.stat().st_uid
        root = self._receipt_directory(owner) / 'originals'
        plan = probe_plan(self._custodied_original(root, owner, pin, 50000, 'live_probe'))
        locator = plan['authorization_source']
        authority = protected(root / (sha256(locator.encode()) + '.probe-authority.json'), owner=owner, maximum=8192)
        scope = strict_json(authority)
        if (not isinstance(scope, dict) or set(scope) != {'schema','source','source_sha256','purpose','entry_sizing'}
                or scope['schema'] != 'qf.live.probe-authority.v1' or scope['source'] != locator
                or scope['purpose'] != PROBE or scope['entry_sizing'] != 'VENUE_MINIMUM'):
            raise ContractError('live_probe_authority_scope')
        original = self._custodied_original(root, owner, scope['source_sha256'], 200000, 'live_probe', '.owner.txt')
        if not original.strip():
            raise ContractError('live_probe_authority_missing')
        prereg = self._custodied_original(root, owner, plan['prereg_sha256'], 50000, 'live_probe')
        if plan['schema'] == 'qf.live.cost-probe-plan.v2':
            row = _json_data(prereg)
            try:
                parent = row['result']['parent_paper']
                freeze = _json_data(self._custodied_original(root, owner, parent['freeze_sha256'], 50000, 'live_probe'))
                config = _json_data(self._custodied_original(root, owner, parent['config_sha256'], 50000, 'live_probe'))
                verify_probe_paper_engine(plan, row, freeze, config)
            except (KeyError, TypeError, AttributeError) as exc:
                raise ContractError('live_probe_paper_engine_original') from exc
        return root, owner, plan, prereg, sha256(authority)

    def _bind_return_probe_drawdown(self, record, files, probe):
        from executor.position_policy import RULE_PROBE

        scope = record['account_gate_scope']
        policy = scope.get('account_policy', {})
        if policy.get('algorithm') != RULE_PROBE:
            return
        _, prereg, binding = probe
        evidence = _json_data(files['evidence.json'])
        checks = evidence.get('comparison_checks') or {}
        pin = evidence.get('paper_drawdown_policy_sha256')
        if ('generated_return_replay_ref' not in evidence and pin is None
                and isinstance(checks, dict) and 'drawdown_within_original_limit' not in checks):
            # A registered v2 paper rule requires its original risk comparison at admission.
            row = strict_json(prereg)
            if not isinstance(row, dict) or not isinstance(row.get('result'), dict):
                raise ContractError('live_probe_candidate_binding')
            trial = row['result']
            paper = trial.get('parent_paper')
            if (trial.get('family') != 'GENERATED_PAST_RETURN_1H' or not isinstance(paper, dict)
                    or paper.get('schema') != 'generated_return_forward/v2'):
                return
        if not isinstance(checks, dict) or checks.get('drawdown_within_original_limit') is not True:
            raise ContractError('live_rule_probe_paper_drawdown_claim')
        self._check_return_probe_drawdown(scope, pin, prereg)
        binding['paper_drawdown_policy_sha256'] = pin

    def _check_return_probe_drawdown(self, scope, pin, prereg):
        from executor.account_gate_v1 import number

        owner = self.db.stat().st_uid
        originals = self._receipt_directory(owner) / 'originals'
        try:
            raw = self._custodied_original(originals, owner, pin, 50000, 'live_rule_probe_risk')
        except FileNotFoundError as exc:
            raise ContractError('live_rule_probe_risk_original_missing') from exc
        original = strict_json(raw)
        account = [scope[k] for k in ('environment', 'exchange', 'account_id')]
        registered = strict_json(prereg)['result']['promotion'].get('drawdown_policy_sha256')
        if registered is not None and registered != pin:
            raise ContractError('live_rule_probe_risk_registration')
        if not isinstance(original, dict):
            raise ContractError('live_rule_probe_risk_account_binding')
        if 'account_policy' in original:
            source = '14_ledgers/research_live_consumer_v1/consumer.sqlite3::runs.record.account_gate_scope.account_policy'
            prior = original['account_policy']
            if (original.get('source') != source or original.get('account_scope_sha256') != sha256(canonical(account))
                    or not isinstance(prior, dict) or original.get('account_policy_sha256') != sha256(canonical(prior))):
                raise ContractError('live_rule_probe_risk_account_binding')
        else:
            # An independently preregistered account threshold must name its own scope and purpose.
            if (registered != pin or original.get('account_scope') != account or
                    original.get('maximum_drawdown_source') != 'existing_account_drawdown_fraction'):
                raise ContractError('live_rule_probe_risk_account_binding')
            prior = original.get('policy', original)
        if (not isinstance(prior, dict) or prior.get('schema_version') != 2
                or prior.get('capital_source') != 'ACCOUNT_EQUITY_AND_AVAILABLE_BALANCE'):
            raise ContractError('live_rule_probe_risk_account_binding')
        try:
            bound = number(prior['drawdown_fraction'])
            admitted = number(scope['account_policy']['drawdown_fraction'])
        except (KeyError, TypeError, ValueError, ArithmeticError) as exc:
            raise ContractError('live_rule_probe_risk_fraction') from exc
        if not 0 < admitted <= bound < 1:
            raise ContractError('live_rule_probe_drawdown_limit')

    def _probe_originals(self, pin, now):
        from executor.native_prepare_profile import protected

        try:
            root, owner, plan, prereg, authority_pin = self._probe_plan_sources(pin)
            raw = protected(root / (pin + '.probe-registration.json'), owner=owner, maximum=8192)
        except FileNotFoundError as exc:
            raise ContractError('live_probe_original_missing') from exc
        registration = strict_json(raw)
        if (not isinstance(registration, dict) or set(registration) != {
                'schema','plan_sha256','registered_at','publisher_source_commit','authority_sha256'}
                or registration['schema'] != 'qf.live.cost-probe-registration.v1' or registration['plan_sha256'] != pin
                or registration['authority_sha256'] != authority_pin
                or not isinstance(registration['publisher_source_commit'], str)
                or not re.fullmatch(r'[0-9a-f]{40}', registration['publisher_source_commit'])
                or not utc(registration['registered_at']) <= utc(plan['start']) <= now < utc(plan['end'])):
            raise ContractError('live_probe_registration_window')
        binding = dict(plan_sha256=pin, authority_sha256=authority_pin, registration_sha256=sha256(raw),
                       registered_at=registration['registered_at'])
        return plan, prereg, binding

    def _probe_package_time(self, manifest):
        """A producer clock cannot move an already received package past registration."""
        with self.intake.connect() as c:
            row = c.execute("SELECT e.at FROM packages p JOIN events e ON e.receipt=p.receipt "
                            "WHERE p.digest=? AND e.status='RECEIVED' ORDER BY e.id LIMIT 1",
                            (identity_hash(manifest),)).fetchone()
        if row is None:
            raise ContractError('live_probe_original_intake_time')
        received = datetime.fromisoformat(row[0])
        if received.utcoffset() is None:
            raise ContractError('live_probe_original_intake_time')
        return min(utc(manifest['generated_at']), received)

    def verify_net_probe_data(self, digest, plan_pin, writer, revision_pin, *, timeframe, now):
        """Verify a registered probe against the existing net writer's policy.

        This contract only identifies rule data. It is never a first-entry
        receipt or a run record and cannot be consumed by candidate selection.
        """
        from executor.current_commission import REGISTERED_RULE_FEES, read_policy
        from executor.live_first_entry_v1 import _registered_return_rule, verified_probe_candidate
        from executor.position_policy import MINIMUM_ENTRY_SIZING, RULE_PROBE, policy_for, validate_policy

        if not all(isinstance(pin, str) and HEX.fullmatch(pin) for pin in (digest, plan_pin, revision_pin)):
            raise ContractError('live_net_probe_identity')
        scope = writer['account_gate_scope']
        policy = validate_policy(policy_for(scope))
        if (writer['mode'] != 'LIVE' or scope['environment'] != 'LIVE' or scope['exchange'] != 'binance'
                or not re.fullmatch(r'live-[0-9a-f]{32}', writer['run_id'])
                or not HEX.fullmatch(writer['package_sha256']) or digest == writer['package_sha256']
                or scope.get('entry_sizing') != MINIMUM_ENTRY_SIZING
                or policy['algorithm'] == RULE_PROBE):
            raise ContractError('live_net_probe_writer_policy')
        manifest, files = self._verified_package(digest, now)
        evidence = _json_data(files['evidence.json'])
        fragment = _json_data(files['config_fragment.json'])
        plan, prereg, binding = self._probe_originals(plan_pin, now)
        if (plan.get('engine') != '2026.11'
                or plan['engine'] != writer['freqtrade_version_required']
                or plan['engine'] != scope['freqtrade_version_required']
                or plan['engine'] != evidence.get('freqtrade_version')):
            raise ContractError('live_net_probe_engine')
        if (fragment['pairs'] != plan['pairs'] or not set(fragment['pairs']) <= set(writer['pairs'])
                or fragment['timeframe'] != timeframe or fragment['trading_mode'] != 'futures'
                or fragment['margin_mode'] != 'isolated' or fragment.get('leverage_max') != 'EXCHANGE'):
            raise ContractError('live_net_probe_market_scope')
        if (evidence.get('qualification') != PROBE or evidence.get('formal_qualification') != 'NOT_GRANTED'
                or not utc(manifest['generated_at']) <= now < utc(manifest['expires_at'])):
            raise ContractError('live_net_probe_evidence_scope')
        account = [scope[k] for k in ('environment', 'exchange', 'account_id')]
        try:
            fees = read_policy(evidence['execution_commission_read'], producer=manifest['producer_id'],
                               scope=account, pairs=fragment['pairs'])
            if (fees['mode'] != REGISTERED_RULE_FEES or fees['plan_sha256'] != plan_pin
                    or fees['plan_valid_until'] != plan['end']):
                raise ValueError('different commission registration')
        except (KeyError, TypeError, ValueError) as error:
            raise ContractError('live_net_probe_commission_scope') from error
        verified_probe_candidate(files, plan, prereg, self._probe_package_time(manifest), utc(binding['registered_at']))
        comparison = evidence.get('comparison_checks')
        if not isinstance(comparison, dict) or comparison.get('drawdown_within_original_limit') is not True:
            raise ContractError('live_rule_probe_paper_drawdown_claim')
        risk_pin = evidence.get('paper_drawdown_policy_sha256')
        self._check_return_probe_drawdown(scope, risk_pin, prereg)
        rule = _registered_return_rule(files, manifest['strategy_class'], plan, prereg)
        return dict(schema='qf.live.net-probe-inputs.v1', package_sha256=digest,
                    writer_run_id=writer['run_id'], writer_package_sha256=writer['package_sha256'],
                    writer_policy_sha256=sha256(canonical(policy)), revision_sha256=revision_pin,
                    strategy_sha256=sha256(files['strategy.py']), params_sha256=sha256(files['params.json']),
                    config_fragment_sha256=sha256(files['config_fragment.json']),
                    evidence_sha256=sha256(files['evidence.json']), paper_drawdown_policy_sha256=risk_pin,
                    package_valid_until=min(manifest['expires_at'], plan['end'], key=utc),
                    entry_sizing=MINIMUM_ENTRY_SIZING,
                    probe_binding=binding, registered_rule=rule)

    def register_live_probe(self, plan_sha256, *, clock, source):
        """Timestamp an independently frozen sampling plan before signing or starting its window."""
        from executor.engineering_source_v1 import publish_nonce
        from executor.native_prepare_profile import protected

        root, owner, plan, _, authority = self._probe_plan_sources(plan_sha256)
        if owner != os.geteuid() or not isinstance(source, str) or not re.fullmatch(r'[0-9a-f]{40}', source):
            raise ContractError('live_probe_registration_owner')
        now = clock()
        path = root / (plan_sha256 + '.probe-registration.json')
        try:
            raw = protected(path, owner=owner, maximum=8192)
        except FileNotFoundError:
            if now > utc(plan['start']):
                raise ContractError('live_probe_registration_late') from None
            raw = canonical(dict(schema='qf.live.cost-probe-registration.v1', plan_sha256=plan_sha256,
                registered_at=now.astimezone(timezone.utc).isoformat().replace('+00:00','Z'),
                publisher_source_commit=source, authority_sha256=authority))
            try:
                publish_nonce(path, raw)
            except FileExistsError:
                pass
            raw = protected(path, owner=owner, maximum=8192)
        _, _, sealed = self._probe_originals(plan_sha256, utc(plan['start']))
        if sealed['registration_sha256'] != sha256(raw) or utc(sealed['registered_at']) > now:
            raise ContractError('live_probe_registration_changed')
        return sha256(raw)

    def _holdout_model_original(self, root, owner, freeze):
        document = strict_json(freeze)
        if type(document) is not dict:
            raise ContractError('live_holdout_freeze_binding')
        try:
            return self._holdout_original(root, owner, document.get('cost_model_sha256'), 50000)
        except FileNotFoundError as error:
            raise ContractError('live_holdout_cost_model_missing') from error

    def _holdout_originals(self, path, owner, evaluation_pin, *, kind=HOLDOUT):
        from executor.native_prepare_profile import protected

        root = path.parent / 'originals'
        try:
            evaluation = self._holdout_original(root, owner, evaluation_pin, 50000)
            description = strict_json(evaluation)
            if type(description) is not dict:
                raise ContractError('live_holdout_original_binding')
            freeze_pin = description.get('freeze_sha256')
            freeze = self._holdout_original(root, owner, freeze_pin, 50000)
            native = self._holdout_original(root, owner, description.get('raw_evaluation_sha256'), 1_000_000)
        except FileNotFoundError as error:
            raise ContractError('live_holdout_original_missing') from error
        try:
            limit = DEVELOPMENT_DIAGNOSTIC_MAX if kind == DEVELOPMENT else 1_000_000
            diagnostics = self._holdout_original(root, owner, description.get('diagnostics_sha256'), limit)
        except FileNotFoundError as error:
            raise ContractError('live_holdout_diagnostic_original_missing') from error
        try:
            registration = protected(root / (freeze_pin + '.registered.json'), owner=owner, maximum=8192)
        except FileNotFoundError as error:
            raise ContractError('live_holdout_registration_missing') from error
        model = self._holdout_model_original(root, owner, freeze)
        exposure = None
        if strict_json(freeze).get('schema') == HISTORICAL_FREEZE:
            pin = description.get('exposure_sha256')
            if pin is None:
                raise ContractError('live_holdout_exposure_missing')
            try:
                exposure = self._holdout_original(root, owner, pin, 8192)
            except FileNotFoundError as error:
                raise ContractError('live_holdout_exposure_missing') from error
        return (freeze, evaluation, native, registration, model, diagnostics), exposure

    def register_live_holdout(self, freeze_pin, *, clock, source, kind=HOLDOUT):
        """Seal an exact freeze before its forward window or historical exposure."""
        from executor.engineering_source_v1 import publish_nonce
        from executor.native_prepare_profile import protected

        owner = self.db.stat().st_uid
        if owner != os.geteuid():
            raise ContractError('live_holdout_registration_owner')
        root = self._receipt_directory(owner) / 'originals'
        freeze = self._holdout_original(root, owner, freeze_pin, 50000)
        model = self._holdout_model_original(root, owner, freeze)
        path = root / (freeze_pin + '.registered.json')
        now = clock()
        try:
            raw = protected(path, owner=owner, maximum=8192)
        except FileNotFoundError:
            registration = holdout_registration(freeze, source, now, model_raw=model, kind=kind)
            try:
                publish_nonce(path, registration)
            except FileExistsError:
                pass
            raw = protected(path, owner=owner, maximum=8192)
        verify_holdout_registration(freeze, raw, now, model_raw=model, kind=kind)
        return sha256(raw)

    def _first_entry_receipt(self, c, manifest, files, record, now, saved):
        from executor.native_prepare_profile import protected

        path = self.live_entry_receipt_path(record['package_sha256'])
        owner = self.db.stat().st_uid
        try:
            self._receipt_directory(owner)
            raw = protected(path, owner=owner, maximum=8192)
        except FileNotFoundError:
            return None
        document = strict_json(raw)
        renewal = None
        training_sha = None
        holdout = None
        probe = None
        signed_at = None
        kind = document.get('kind') if isinstance(document, dict) else None
        if kind in EVALUATED_MINIMUM:
            holdout = self._holdout_originals(path, owner, document.get('original_sha256'), kind=kind)
        elif kind == PROBE:
            probe = self._probe_originals(document.get('original_sha256'), now)
            self._bind_return_probe_drawdown(record, files, probe)
            signed_at = self._probe_package_time(manifest)
        elif kind == RENEWAL:
            if saved and saved.get('kind') != RENEWAL:
                raise ContractError('live_first_entry_admission_required')
            previous = (saved['previous_digest'], saved['previous_run_id']) if saved else None
            rolling = self._rollover_proof(c, manifest, files, record, now, previous=previous)
            if rolling is None or document.get('decision') != rolling[0]:
                raise ContractError('live_renewal_training_binding')
            renewal, originals = rolling
            from executor.native_renewal_custody import original_training_sha256
            training_sha = original_training_sha256(self.directory, owner, originals,
                observer_pin=renewal.get('trainer_observation_transition', {}).get('observer'))
        return protected_first_entry(raw, record, files, now, renewal=renewal,
                                     renewal_original_sha256=training_sha, holdout=holdout, probe=probe,
                                     signed_at=signed_at)

    def _current_rollover_predecessor(self, record):
        """Use local Root selection and switch, rather than an incoming lineage claim."""
        from executor.native_prepare_profile import protected

        path = Path(record['account_gate_scope']['live_switch_file'])
        owner = self.db.stat().st_uid
        try:
            switch = strict_json(protected(path, owner=owner, maximum=8192))
            configuration = strict_json(protected(path.with_name('native_live_runtime.json'),
                                                   owner=owner, maximum=50000))
        except FileNotFoundError:
            return None
        digest = switch.get('package_sha256')
        run = switch.get('run_id')
        if (switch.get('phase') != 'ON' or switch.get('enabled') is not True
                or switch.get('manage_existing') is not True or type(digest) is not str
                or not HEX.fullmatch(digest) or type(run) is not str
                or not re.fullmatch(r'live-[0-9a-f]{32}', run)
                or configuration.get('selected_package_sha256') != digest):
            return None
        return digest, run

    def _renewal_root_holdout(self, before):
        from executor.native_prepare_profile import protected

        def read_receipt(digest, expected_sha):
            raw = protected(self.live_entry_receipt_path(digest), owner=self.db.stat().st_uid, maximum=8192)
            if sha256(raw) != expected_sha:
                raise ContractError('live_renewal_predecessor_receipt_changed')
            receipt = strict_json(raw)
            if receipt.get('kind') == HOLDOUT:
                decision = receipt.get('decision')
                if not isinstance(decision, dict):
                    raise ContractError('live_renewal_predecessor_admission')
                # Prior versions bound this field only for self-declared historical exposure.
                if 'exposure_sha256' in decision:
                    raise ContractError('live_holdout_first_exposure_needs_independent_evidence')
            return receipt

        prior = before.get('live_entry_admission')
        if not isinstance(prior, dict) or prior.get('kind') not in (HOLDOUT, RENEWAL):
            raise ContractError('live_renewal_predecessor_admission')
        self._recorded_live_admission(before)
        package = before['package_sha256']
        receipt = read_receipt(package, prior['receipt_sha256'])
        if receipt.get('package_sha256') != package or receipt.get('kind') != prior['kind']:
            raise ContractError('live_renewal_predecessor_admission')
        if prior['kind'] == HOLDOUT:
            return {'package_sha256': package, 'receipt_sha256': prior['receipt_sha256']}
        anchor = prior.get('root_holdout')
        if (not isinstance(anchor, dict) or set(anchor) != {'package_sha256', 'receipt_sha256'}
                or any(type(pin) is not str or not HEX.fullmatch(pin) for pin in anchor.values())
                or receipt['decision'].get('root_holdout') != anchor):
            raise ContractError('live_renewal_predecessor_admission')
        root = read_receipt(anchor['package_sha256'], anchor['receipt_sha256'])
        if root.get('kind') != HOLDOUT or root.get('package_sha256') != anchor['package_sha256']:
            raise ContractError('live_renewal_predecessor_admission')
        return anchor

    def _rollover_proof(self, c, manifest, files, record, now, previous=None):
        current = rolling_checkpoint_identity(manifest, files, record, with_exports=True)
        if current is None:
            return None
        binding = self._current_rollover_predecessor(record) if previous is None else previous
        if binding is None:
            return None
        digest, run = binding
        original = c.execute('SELECT prepared_at,record,status FROM runs WHERE digest=? AND run_id=?',
                             (digest, run)).fetchone()
        statuses = ('RUNNING',) if previous is None else ('RUNNING', 'STOPPED')
        if original is None or original[2] not in statuses:
            return None
        before = json.loads(original[1])
        if before.get('freqtrade_version_required') != record['account_gate_scope'].get('freqtrade_version_required'):
            return None
        old_manifest, old_files = self._verified_package(digest, utc(original[0]))
        self._check_prepared(before)
        root_holdout = self._renewal_root_holdout(before)
        old = rolling_checkpoint_identity(old_manifest, old_files, before)
        transition = old is not None and old['sha256'] != current['sha256']
        if transition:
            old = rolling_checkpoint_identity(old_manifest, old_files, before, normalize_legacy_trainer=True)
        if not is_forward_checkpoint(current, old, observed_at=int(now.timestamp())):
            return None
        decision = {'previous_digest': digest, 'previous_run_id': run,
                    'previous_record_sha256': sha256(canonical(before)), 'lineage_sha256': current['sha256'],
                    'checkpoints': current['checkpoints'], 'root_holdout': root_holdout}
        if transition:
            decision['trainer_observation_transition'] = dict(R1314_TRAINER_OBSERVATION)
        advanced = {pair: export for pair, export in current['exports'].items()
                    if current['checkpoints'][pair]['trained_at'] > old['checkpoints'][pair]['trained_at']}
        return decision, advanced

    def _candidate_profile(self, digest, manifest, files, path, run_id, mode, version, now, profile_pin):
        from executor.native_prepare_profile import prepare_profile

        fragment = strict_json(files['config_fragment.json'])
        evidence = _json_data(files['evidence.json'])
        current_request = evidence.get('execution_commission_read')
        profile, artifacts = prepare_profile(path, owner=self.db.stat().st_uid, record={
            'run_id': run_id, 'package_sha256': digest, 'mode': mode, 'freqtrade_version_required': version,
            'expires_at': manifest['expires_at'], 'pairs': fragment['pairs'],
            **({'execution_commission_read': current_request} if current_request is not None else {})},
            manifest=manifest, now=now, expected_sha256=profile_pin)
        _policy_strategy(files['strategy.py'], manifest['strategy_class'], profile['account_gate_scope'],
                         fragment=fragment, evidence=evidence)
        return profile, artifacts

    def _live_renewal_inputs(self, digest, native_profile, now):
        from executor.native_prepare_profile import execution_run_id

        if type(digest) is not str or not HEX.fullmatch(digest):
            raise ContractError('consumer_package_hash')
        manifest, files = self._verified_package(digest, now)
        version = _json_data(files['evidence.json'])['freqtrade_version']
        run_id = execution_run_id(digest, version, 'LIVE')
        profile, _ = self._candidate_profile(digest, manifest, files, native_profile, run_id, 'LIVE', version, now, None)
        scope = profile['account_gate_scope']
        record = dict(profile, package_sha256=digest, mode='LIVE', producer_id=manifest['producer_id'],
                      strategy_class=manifest['strategy_class'], expires_at=manifest['expires_at'],
                      pairs=strict_json(files['config_fragment.json'])['pairs'])
        commission = _current_commission_policy(manifest, files, scope)
        if commission is not None:
            record['execution_commission_read'] = commission
        with self.connect() as c:
            if c.execute('SELECT 1 FROM runs WHERE digest=?', (digest,)).fetchone():
                raise ContractError('live_renewal_receipt_existing_run')
            rolling = self._rollover_proof(c, manifest, files, record, now)
        if rolling is None:
            raise ContractError('live_renewal_training_binding')
        decision, originals = rolling
        return record, files, decision, originals

    def _live_renewal_receipt(self, digest, record, files, decision, originals, now):
        from executor.native_renewal_custody import original_training_sha256

        original_sha = original_training_sha256(self.directory, self.db.stat().st_uid, originals,
            observer_pin=decision.get('trainer_observation_transition', {}).get('observer'))
        valid_until = min(utc(record['expires_at']),
                          *(datetime.fromtimestamp(x['valid_until'], timezone.utc) for x in decision['checkpoints'].values()))
        raw = canonical({'schema_version': 1, 'kind': RENEWAL, 'package_sha256': digest,
                         'profile_sha256': record['native_profile_sha256'], 'evidence_sha256': sha256(files['evidence.json']),
                         'original_sha256': original_sha, 'valid_until': valid_until.strftime('%Y-%m-%dT%H:%M:%SZ'),
                         'decision': decision})
        protected_first_entry(raw, record, files, now, renewal=decision, renewal_original_sha256=original_sha)
        return raw

    def plan_live_renewal(self, digest, native_profile, *, now):
        """Return the exact receipt bytes to a separate protected local writer."""
        inputs = self._live_renewal_inputs(digest, native_profile, now)
        return self._live_renewal_receipt(digest, *inputs, now)

    def publish_live_holdout(self, digest, native_profile, *, now, evaluation_sha256, kind=HOLDOUT):
        """Publish from the separately custodied evaluation under the selection lock."""
        if kind not in EVALUATED_MINIMUM:
            raise ContractError('live_minimum_evidence_scope')
        return self._publish_live_first(digest, native_profile, now, kind, evaluation_sha256)

    def publish_live_probe(self, digest, native_profile, *, now, plan_sha256):
        """Publish only the prospective sampling plan matching these signed inputs."""
        return self._publish_live_first(digest, native_profile, now, PROBE, plan_sha256)

    def _bind_development_request(self, target, owner, manifest, files, originals):
        """Check the Mini nomination committed by the signed package version."""
        version = manifest['package_version']
        if not version.startswith('development-'):
            return  # Earlier development packages did not carry a nomination.
        pin = version.removeprefix('development-')
        if not HEX.fullmatch(pin):
            raise ContractError('live_development_request_binding')
        freeze, evaluation, _, registration, _, _ = originals
        expiry = manifest['expires_at']
        expected = dict(schema='qf.native.development-package.v1',
                        strategy_class=manifest['strategy_class'], not_after=expiry,
                        files={name: sha256(raw) for name, raw in files.items()},
                        freeze_sha256=sha256(freeze), registration_sha256=sha256(registration),
                        evaluation_sha256=sha256(evaluation))
        # The producer can cap the signed lifetime below the requested cutoff.
        # Use expiry only if it reconstructs the exact signed nomination.
        if sha256(canonical(expected)) == pin:
            return
        try:
            raw = self._holdout_original(target.parent / 'originals', owner, pin, 50_000)
        except FileNotFoundError as exc:
            raise ContractError('live_development_request_binding') from exc
        request = strict_json(raw)
        if type(request) is not dict or type(request.get('not_after')) is not str:
            raise ContractError('live_development_request_binding')
        expected['not_after'] = request['not_after']
        if request != expected or utc(expiry) > utc(request['not_after']):
            raise ContractError('live_development_request_binding')

    def _publish_live_first(self, digest, native_profile, now, kind, original_pin):
        from executor.engineering_source_v1 import publish_nonce
        from executor.native_prepare_profile import execution_run_id, protected

        if type(digest) is not str or not HEX.fullmatch(digest):
            raise ContractError('consumer_package_hash')
        with self.connect() as connection:
            existing = connection.execute('SELECT record FROM runs WHERE digest=?', (digest,)).fetchone()
        manifest, files = self._verified_package(digest, now)
        version = _json_data(files['evidence.json'])['freqtrade_version']
        run_id = execution_run_id(digest, version, 'LIVE')
        profile, _ = self._candidate_profile(digest, manifest, files, native_profile, run_id, 'LIVE', version, now, None)
        _current_commission_policy(manifest, files, profile['account_gate_scope'])
        record = dict(profile, package_sha256=digest, expires_at=manifest['expires_at'],
                      freqtrade_version_required=version, strategy_class=manifest['strategy_class'])
        target = self.live_entry_receipt_path(digest)
        owner = self.db.stat().st_uid
        if owner != os.geteuid():
            raise ContractError('live_entry_receipt_directory')
        self._receipt_directory(owner)
        valid_until = manifest['expires_at']
        if kind == PROBE:
            probe = self._probe_originals(original_pin, now)
            self._bind_return_probe_drawdown(record, files, probe)
            plan = probe[0]
            decision = {'experiment_id': plan['experiment_id']}
            if utc(plan['end']) < utc(valid_until):
                valid_until = plan['end']
            inputs = dict(probe=probe, signed_at=self._probe_package_time(manifest))
        else:
            originals, exposure = self._holdout_originals(target, owner, original_pin, kind=kind)
            if kind == DEVELOPMENT:
                self._bind_development_request(target, owner, manifest, files, originals)
            decision = verified_holdout_decision(*originals, files, now, strategy=manifest['strategy_class'],
                                                 exposure_raw=exposure, kind=kind)
            inputs = dict(holdout=(originals, exposure))
        raw = canonical(dict(schema_version=1, kind=kind, package_sha256=digest,
            profile_sha256=record['native_profile_sha256'], evidence_sha256=sha256(files['evidence.json']),
            original_sha256=original_pin, valid_until=valid_until, decision=decision))
        proof = protected_first_entry(raw, record, files, now, **inputs)
        error_prefix = {HOLDOUT: 'live_holdout', DEVELOPMENT: 'live_development', PROBE: 'live_probe'}[kind]
        if existing is not None and json.loads(existing[0]).get('live_entry_admission') != proof:
            raise ContractError(error_prefix + '_receipt_existing_run')
        try:
            saved = protected(target, owner=owner, maximum=8192)
        except FileNotFoundError:
            if existing is not None:
                raise ContractError(error_prefix + '_receipt_existing_run') from None
            try:
                publish_nonce(target, raw)
            except FileExistsError:
                pass
            saved = protected(target, owner=owner, maximum=8192)
        if saved != raw:
            raise ContractError(error_prefix + '_protected_receipt_conflict')
        return proof['receipt_sha256']

    def publish_live_renewal(self, digest, native_profile, *, now, expected_original_sha256, expected_predecessor,
                             captures=None):
        """Publish a reviewed custody binding under the caller's live selection lock."""
        from executor.native_prepare_profile import protected
        from executor.native_test_rotation import atomic

        if type(expected_original_sha256) is not str or not HEX.fullmatch(expected_original_sha256):
            raise ContractError('live_renewal_expected_original')
        record, files, decision, originals = self._live_renewal_inputs(digest, native_profile, now)
        if (decision['previous_digest'], decision['previous_run_id'],
                decision['previous_record_sha256']) != expected_predecessor:
            raise ContractError('live_renewal_publisher_predecessor_changed')
        owner = self.db.stat().st_uid
        target = self.live_entry_receipt_path(digest)
        root = target.parent
        try:
            identity = root.lstat()
        except FileNotFoundError as error:
            raise ContractError('live_entry_receipt_directory') from error
        if (owner != os.geteuid() or not stat.S_ISDIR(identity.st_mode) or identity.st_uid != owner
                or identity.st_mode & 0o022 or root.resolve() != root):
            raise ContractError('live_entry_receipt_directory')
        if captures is not None:
            from executor.native_renewal_custody import retain_trainer_originals

            if not originals.keys() <= captures.keys() or any(
                    json.loads(captures[pair][0]) != export for pair, export in originals.items()):
                raise ContractError('live_renewal_export_original_changed')
            retain_trainer_originals(self.directory, owner, captures, expected_sha256=expected_original_sha256)
        raw = self._live_renewal_receipt(digest, record, files, decision, originals, now)
        if captures is None and strict_json(raw)['original_sha256'] != expected_original_sha256:
            raise ContractError('live_renewal_expected_original')
        try:
            saved = protected(target, owner=owner, maximum=8192)
        except FileNotFoundError:
            atomic(target, raw)
            saved = protected(target, owner=owner, maximum=8192)
        if saved != raw:
            raise ContractError('live_renewal_protected_receipt_conflict')
        return sha256(saved)

    def _admit_live_preparation(self, c, manifest, files, record, now, *, existing=False):
        if utc(record['expires_at']) <= now:
            raise ContractError('live_first_entry_expired')
        saved = self._recorded_live_admission(record) if existing else None
        proof = self._first_entry_receipt(c, manifest, files, record, now, saved)
        if proof is None:
            raise LiveEntryReceiptPending()
        if existing and proof != saved:
            raise ContractError('live_first_entry_admission_required')
        return proof

    def _recorded_live_admission(self, record):
        from executor.native_prepare_profile import protected

        proof = record.get('live_entry_admission')
        if not isinstance(proof, dict) or proof.get('kind') not in (*EVALUATED_MINIMUM, PROBE, RENEWAL):
            raise ContractError('live_prepared_admission_missing')
        binding = self.directory / record['package_sha256'] / 'input/binding.json'
        if protected(binding, owner=self.db.stat().st_uid, maximum=50000) != canonical(record):
            raise ContractError('live_prepared_admission_binding_changed')
        return proof

    def check_live_selection(self, digest, *, now=None, predecessor=None, connection=None,
                             committed_proof_sha256=None):
        """Verify a prepared selection before retiring the predecessor or starting it."""
        if connection is None:
            with self.connect() as c:
                return self.check_live_selection(digest, now=now, predecessor=predecessor, connection=c,
                                                 committed_proof_sha256=committed_proof_sha256)
        _, _, _, proof = self._verified_live_selection(connection, digest,
            now=now or datetime.now(timezone.utc), predecessor=predecessor,
            committed_proof_sha256=committed_proof_sha256)
        return sha256(canonical(proof))

    def _verified_live_selection(self, connection, digest, *, now, predecessor, committed_proof_sha256=None):
        row = connection.execute('SELECT prepared_at,record,status FROM runs WHERE digest=?', (digest,)).fetchone()
        if row is None or row[2] != 'PREPARED':
            raise ContractError('live_first_entry_not_prepared')
        record = json.loads(row[1])
        if record.get('mode') != 'LIVE' or record.get('package_sha256') != digest:
            raise ContractError('live_first_entry_prepared_identity')
        manifest, files = self._verified_package(digest, utc(row[0]))
        self._check_prepared(record)
        if committed_proof_sha256 is not None:
            proof = self._recorded_live_admission(record)
            if sha256(canonical(proof)) != committed_proof_sha256:
                raise ContractError('live_committed_admission_changed')
        else:
            proof = self._admit_live_preparation(connection, manifest, files, record, now, existing=True)
        if proof['kind'] == RENEWAL and proof['previous_digest'] != predecessor:
            raise ContractError('live_renewal_selection_predecessor_changed')
        return record, manifest, files, proof

    def prepare(self, digest, *, now=None, native_profile=None, execution_mode='DRYRUN',
                native_profile_sha256=None):
        """Reverify stored ZIP/key, then exclusive prepare or resume same run.

        Expired new packages fail. A previously prepared expired run remains
        identifiable for exit/reconciliation, with new_entries_allowed=False.
        The external trusted guardian must enforce that flag at runtime.
        """
        if execution_mode not in ('DRYRUN','LIVE'):
            raise ContractError('consumer_live_protected_profile_required')
        if type(digest) is not str or not HEX.fullmatch(digest):
            raise ContractError("consumer_package_hash")
        if native_profile_sha256 is not None and (
                native_profile is None or type(native_profile_sha256) is not str
                or not HEX.fullmatch(native_profile_sha256)):
            raise ContractError('native_profile_preparation_pin')
        now = now or datetime.now(timezone.utc)
        with self.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            old = c.execute("SELECT prepared_at,record,status FROM runs WHERE digest=?", (digest,)).fetchone()
            # Existing runs may manage positions after expiry; never refresh times.
            manifest, files = self._verified_package(digest, utc(old[0]) if old else now)
            version=_json_data(files['evidence.json'])['freqtrade_version']
            if old:
                record = json.loads(old[1])
                if record.get('mode')!=execution_mode:
                    raise ContractError('consumer_TEST_LIVE_namespace_conflict')
                if record.get('freqtrade_version_required')!=version:
                    raise ContractError('existing_run_engine_immutable')
                if native_profile is not None:
                    from executor.native_prepare_profile import protected
                    profile_pin = sha256(protected(native_profile, owner=self.db.stat().st_uid, maximum=16384))
                    if profile_pin != record.get("native_profile_sha256"):
                        raise ContractError("existing_run_native_profile_immutable")
                    if native_profile_sha256 is not None and profile_pin != native_profile_sha256:
                        raise ContractError('native_profile_preparation_pin')
                self._check_prepared(record)
                if record.get('execution_commission_read') != _current_commission_policy(
                        manifest, files, record.get('account_gate_scope', {}), existing=True):
                    raise ContractError('existing_run_commission_policy_immutable')
                if old[2] == 'PREPARED':
                    _policy_strategy(files['strategy.py'], manifest['strategy_class'],
                                     record.get('account_gate_scope', {}),
                                     fragment=_json_data(files['config_fragment.json']),
                                     evidence=_json_data(files['evidence.json']))
                    if execution_mode == 'LIVE':
                        from executor.position_policy import RULE_PROBE
                        managed_only = (record['account_gate_scope'].get('account_policy', {}).get('algorithm') == RULE_PROBE
                                        and record.get('execution_commission_read') is None)
                        if native_profile is None or managed_only:
                            # The supervisor is reopening the durable selection.
                            # An elapsed deadline still closes its ordinary entry gate.
                            self._recorded_live_admission(record)
                        else:
                            self._admit_live_preparation(c, manifest, files, record, now, existing=True)
                new_entries = (self.live_entry_authorized(record, now) if execution_mode == 'LIVE'
                               else utc(manifest['expires_at']) > now)
                return {**record, "resumed": True, "new_entries_allowed": new_entries}
            if execution_mode=='LIVE' and native_profile is None:
                raise ContractError('consumer_live_protected_profile_required')
            cls = manifest["strategy_class"]
            mode = parameter_mode(files["params.json"], cls, files["strategy.py"])
            frozen = projection(files["params.json"], files["strategy.py"], cls) if mode == FROZEN_MODE else None
            fragment = strict_json(files["config_fragment.json"])
            if frozen and frozen["timeframe"] != fragment["timeframe"]:
                raise ContractError("source_frozen_config_timeframe_mismatch")
            from executor.account_native_client import hub_engine_for
            from executor.native_prepare_profile import execution_run_id
            if hub_engine_for(version) is not None and native_profile is None:
                raise ContractError('native_fixed_' + version.replace('.', '_') + '_profile_required')
            run_id = execution_run_id(digest,version,execution_mode)
            profile_extra, profile_artifacts = {}, {}
            if native_profile is not None:
                profile_extra, profile_artifacts = self._candidate_profile(
                    digest, manifest, files, native_profile, run_id, execution_mode, version, now, native_profile_sha256)
            scope = profile_extra.get('account_gate_scope', {})
            commission_read = _current_commission_policy(manifest, files, scope)
            admission = None
            if execution_mode == 'LIVE':
                binding = dict(profile_extra, package_sha256=digest, mode=execution_mode,
                               freqtrade_version_required=version, producer_id=manifest['producer_id'], strategy_class=cls, pairs=fragment['pairs'],
                               expires_at=manifest['expires_at'])
                if commission_read is not None:
                    binding['execution_commission_read'] = commission_read
                admission = self._admit_live_preparation(c, manifest, files, binding, now)
            run = self.directory / digest
            if run.exists():
                # Interrupted filesystem preparation is not silently adopted.
                raise ContractError("orphan_preparation_requires_local_reconcile")
            inp, state = run / "input", run / "state"
            (inp / "strategies").mkdir(parents=True, mode=0o755)
            (inp / "strategies").chmod(0o755)
            state.mkdir(mode=0o700)
            _write(inp / "strategies/strategy.py", files["strategy.py"])
            if mode == "OFFICIAL_SIDECAR":
                _write(inp / "strategies/strategy.json", files["params.json"])
            validator_hash = None
            if mode == FROZEN_MODE:
                # Flat metadata is not official Hyperopt params. Keep its exact
                # original bytes outside the strategy sidecar discovery path.
                _write(inp / "params.json", files["params.json"])
                helper = Path(__file__).with_name("source_frozen_parameters.py").read_bytes()
                validator_hash = sha256(helper)
                _write(inp / "qf_source_frozen_params.py", helper)
            scope=profile_extra.get('account_gate_scope',{})
            if scope.get('account_policy',{}).get('schema_version')==2 and fragment['leverage_max']!='EXCHANGE':
                raise ContractError('new_dynamic_signed_package_required')
            conf = _json(config_for(fragment,execution_mode,account_policy=scope.get('account_policy'),
                                   simulation_wallet=scope.get('simulation_wallet')))
            _write(inp / "config.json", conf)
            _write(inp / "manifest.json", canonical(manifest))
            record = {
                "schema_version": 1, "package_sha256": digest,
                "receipt_id": "package-" + digest, "producer_id": manifest["producer_id"],
                "strategy_class": cls, "run_id": run_id, "mode": execution_mode,
                "freqtrade_version_required": version, "expires_at": manifest["expires_at"],
                "strategy_sha256": sha256(files["strategy.py"]),
                "params_sha256": sha256(files["params.json"]), "params_mode": mode,
                "config_sha256": sha256(conf), "leverage_max": "EXCHANGE" if scope.get("account_policy",{}).get("schema_version")==2 else (1 if execution_mode=='LIVE' else fragment["leverage_max"]),
                "pairs": fragment["pairs"], "isolation": "NOT_RUN",
                "loaded_runtime": "UNKNOWN", "risk_guardian": "NOT_IMPLEMENTED",
            }
            if mode == FROZEN_MODE:
                record.update(source_frozen_metadata=frozen,
                              source_frozen_validator_sha256=validator_hash)
            if commission_read is not None:
                record['execution_commission_read'] = commission_read
            if admission is not None:
                record['live_entry_admission'] = admission
            if native_profile is not None:
                # Already validated before creating this run's filesystem.
                for name, data in profile_artifacts.items():
                    (inp / name).parent.mkdir(mode=0o755, parents=True, exist_ok=True)
                    (inp / name).parent.chmod(0o755)
                    _write(inp / name, data)
                record.update(profile_extra)
            _write(inp / "binding.json", canonical(record))
            stamp = now.isoformat().replace("+00:00", "Z")
            c.execute("INSERT INTO runs VALUES(?,?,?,?,?)", (digest, run_id, "PREPARED", stamp, canonical(record)))
            return {**record, "resumed": False, "new_entries_allowed": True}

    def _check_prepared(self, r):
        inp = self.directory / r["package_sha256"] / "input"
        from executor.native_prepare_profile import check_profile
        check_profile(inp, r, owner=self.db.stat().st_uid)
        for name, h in (("strategies/strategy.py", r["strategy_sha256"]),
                        ("config.json", r["config_sha256"])):
            p = inp / name
            if p.is_symlink() or not p.is_file() or sha256(p.read_bytes()) != h:
                raise ContractError("prepared_input_changed")
        side = inp / "strategies/strategy.json"
        if r["params_mode"] == "OFFICIAL_SIDECAR":
            if side.is_symlink() or sha256(side.read_bytes()) != r["params_sha256"]:
                raise ContractError("prepared_parameters_changed")
        elif side.exists():
            raise ContractError("unexpected_parameter_sidecar")
        if r["params_mode"] == FROZEN_MODE:
            for name, expected in (("params.json", r["params_sha256"]),
                                   ("qf_source_frozen_params.py", r["source_frozen_validator_sha256"])):
                p = inp / name
                if p.is_symlink() or not p.is_file() or sha256(p.read_bytes()) != expected:
                    raise ContractError("source_frozen_input_changed")
            try:
                frozen = projection((inp / "params.json").read_bytes(),
                                    (inp / "strategies/strategy.py").read_bytes(), r["strategy_class"])
            except FrozenMetadataError as e:
                raise ContractError("source_frozen_" + str(e)) from None
            if frozen != r["source_frozen_metadata"]:
                raise ContractError("source_frozen_binding_changed")

    def _authoritative(self, record):
        with self.connect() as c:
            row = c.execute("SELECT record FROM runs WHERE digest=?", (record.get("package_sha256"),)).fetchone()
        if row is None:
            raise ContractError("run_not_prepared")
        expected = json.loads(row[0])
        if any(record.get(k) != v for k, v in expected.items()) or set(record) - set(expected) - {"resumed", "new_entries_allowed"}:
            raise ContractError("run_binding_changed")
        self._check_prepared(expected)
        return expected

    def container_plan(self, record, limits):
        """Fixed Docker argv only; does NOT launch, chown, mount or assert PASS.

        Main preflight must independently prove: image/version provenance,
        fixed egress network policy, state filesystem quota, UID permissions,
        >=25% host memory reserve and runtime leverage/expiry/reconcile guardian.
        A file/hash saying PASS does not prove those properties.
        """
        from executor.native_prepare_profile import require_runtime_adapter
        require_runtime_adapter(record)
        if 'native_profile_sha256' in record:
            raise ContractError('account_bridge_requires_original_native_observer')
        limits.validate()
        record = self._authoritative(record)
        base = self.directory / record["package_sha256"]
        if any(x in str(base) for x in (",", "\n", "\r")):
            raise ContractError("container_mount_path")
        argv = ["docker", "run", "--detach", "--pull=never", "--read-only", "--init",
                "--name", "qf-" + record["run_id"], "--restart=no", "--stop-timeout=30",
                "--user", f"{UID}:{UID}", "--cap-drop=ALL",
                "--security-opt=no-new-privileges:true", "--pids-limit", str(limits.pids),
                "--memory", str(limits.memory_bytes), "--memory-swap", str(limits.memory_bytes),
                "--cpus", f"{limits.cpu_millis / 1000:.3f}", "--network", NETWORK,
                "--ulimit", "core=0", "--ulimit", "nofile=1024:1024", "--log-driver=none",
                "--tmpfs", "/tmp:rw,noexec,nosuid,nodev,size=16777216",
                "--mount", f"type=bind,src={base / 'input'},dst=/input,readonly,bind-propagation=rprivate",
                "--mount", f"type=bind,src={base / 'state'},dst=/state,bind-propagation=rprivate",
                "--env", "HOME=/state/home"]
        for source, target in limits.readonly_runtime_mounts:
            argv += ["--mount", f"type=bind,src={source},dst={target},readonly,bind-propagation=rprivate"]
        argv += ["--entrypoint", limits.python_entry, limits.image,
                "-B", "-m", "freqtrade", "trade", "--dry-run", "--config", "/input/config.json",
                "--userdir", "/state/user_data", "--strategy-path", "/input/strategies",
                "--strategy", record["strategy_class"], "--db-url", "sqlite:////state/trades.dryrun.sqlite",
                "--logfile", "/state/freqtrade.log"]
        return {"argv": argv, "package_sha256": record["package_sha256"], "run_id": record["run_id"],
                "plan_sha256": sha256(_json(argv)), "local_preflight_sha256": limits.local_preflight_sha256,
                "state_hard_quota_required": limits.state_bytes, "launched": False,
                "isolation": "UNVERIFIED", "blocker": "runtime_guardian_and_local_preflight_required"}

    def bind_order(self, record, *, pair, order_id, trade_id, status, signal_at, order_at, snapshot_sha256):
        """Persist a trusted external collector's real dry-run order observation.

        No order creation or transition is performed. Caller must obtain these
        fields from this run's actual Freqtrade DB; test observations are not
        runtime proof. Missing signal time is UNKNOWN, never invented from order.
        """
        record = self._authoritative(record)
        if (pair not in record["pairs"] or type(order_id) is not str or not 1 <= len(order_id) <= 255
                or type(trade_id) is not int or trade_id < 1
                or status not in ("open", "closed", "canceled", "expired", "rejected")
                or type(snapshot_sha256) is not str or not HEX.fullmatch(snapshot_sha256)):
            raise ContractError("order_binding_fields")
        utc(order_at)
        if signal_at != "UNKNOWN":
            utc(signal_at)
        body = {"package_sha256": record["package_sha256"], "run_id": record["run_id"],
                "strategy_class": record["strategy_class"], "pair": pair, "order_id": order_id,
                "trade_id": trade_id, "status": status, "signal_at": signal_at,
                "order_at": order_at, "snapshot_sha256": snapshot_sha256, "mode": record['mode']}
        event_id = sha256(canonical(body))
        with self.connect() as c:
            row = c.execute("SELECT run_id FROM runs WHERE digest=?", (record["package_sha256"],)).fetchone()
            if row != (record["run_id"],):
                raise ContractError("order_run_not_prepared")
            duplicate = c.execute("SELECT 1 FROM order_events WHERE event_id=?", (event_id,)).fetchone() is not None
            c.execute("INSERT OR IGNORE INTO order_events VALUES(?,?,?)", (event_id, record["run_id"], canonical(body)))
        return {**body, "event_id": event_id, "duplicate": duplicate,
                "signal_binding": "UNKNOWN" if signal_at == "UNKNOWN" else "RECORDED_NOT_INDEPENDENTLY_VERIFIED"}
