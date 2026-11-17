"""Candidate single-bot Docker actuator + read-only native SQLite collector.

No package-controlled commands or mounts. Local Main supplies the pinned runtime
and protected preflight. This module is never imported into the intake API.
"""
from __future__ import annotations
from contextlib import closing
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import fcntl
import json
import os
from pathlib import Path
import re
import signal
import sqlite3
import ssl
import stat
import subprocess
import threading
import urllib.request

from producer.contract_v1 import ContractError, canonical, sha256, utc
from executor.freqtrade_consumer import Consumer, Limits, NETWORK, UID, _json, _write

PUBLIC_OBSERVATION_REASONS = {
    "loaded_runtime_not_fresh_or_bound", "native_dryrun_database_unavailable",
    "native_trade_binding", "native_order_binding", "native_filled_position_mismatch",
    "native_collection_capacity_no_truncation", "signal_collection_capacity_no_truncation",
    "native_position_leverage", "independent_market_stale", "independent_market_unavailable",
    "native_order_status_unknown", "order_observation_capacity_no_truncation",
    "nonfinite_native_ledger", "quote_pair", "quote_size", "quote_market",
    "quote_exchange_time_required", "quote_exchange_stale_or_future", "host_memory_unknown",
}


def _decimal(value):
    d = Decimal(str(value if value is not None else 0))
    if not d.is_finite():
        raise ContractError("nonfinite_native_ledger")
    return d


def _atomic(path, data):
    path = Path(path)
    if path.is_symlink() or path.with_suffix(path.suffix + ".tmp").is_symlink():
        raise ContractError("control_symlink")
    temp = path.with_suffix(path.suffix + ".tmp")
    try:
        with open(temp, "wb") as f:
            os.fchmod(f.fileno(), 0o444)
            f.write(_json(data)); f.flush(); os.fsync(f.fileno())
        os.replace(temp, path)
        directory = os.open(path.parent, os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0))
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if temp.exists():
            temp.unlink()


def _host_memory():
    values = {}
    for row in Path("/proc/meminfo").read_text().splitlines():
        key, _, rest = row.partition(":")
        if key in ("MemTotal", "MemAvailable"):
            values[key] = int(rest.split()[0]) * 1024
    if set(values) != {"MemTotal", "MemAvailable"}:
        raise ContractError("host_memory_unknown")
    return values["MemTotal"], values["MemAvailable"]


def public_quotes(pairs, *, observation_sink=None):
    """Independent fixed Binance public endpoint; never account credentials."""
    op = urllib.request.build_opener(urllib.request.ProxyHandler({}),
                                    urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    result = {}
    for pair in pairs:
        if not re.fullmatch(r"[A-Z0-9]{1,32}/USDT:USDT",pair):
            raise ContractError("quote_pair")
        symbol = pair.split("/")[0] + "USDT"
        url = "https://fapi.binance.com/fapi/v1/ticker/bookTicker?symbol=" + symbol
        request_started = datetime.now(timezone.utc) if observation_sink is not None else None
        with op.open(url, timeout=10) as response:
            raw = response.read(50_001)
        received = datetime.now(timezone.utc) if observation_sink is not None else None
        if len(raw) > 50_000:
            raise ContractError("quote_size")
        value = json.loads(raw)
        bid, ask = _decimal(value["bidPrice"]), _decimal(value["askPrice"])
        if value.get("symbol") != symbol or not 0 < bid <= ask:
            raise ContractError("quote_market")
        collected = datetime.now(timezone.utc)
        if type(value.get("time")) is not int:
            raise ContractError("quote_exchange_time_required")
        exchange_at = datetime.fromtimestamp(value["time"] / 1000, timezone.utc)
        if not 0 <= (collected - exchange_at).total_seconds() <= 20:
            raise ContractError("quote_exchange_stale_or_future")
        if observation_sink is not None:
            try:
                observation_sink(pair, raw, request_started.isoformat().replace("+00:00", "Z"),
                                 received.isoformat().replace("+00:00", "Z"))
            except Exception:
                pass  # Optional source faults never replace the original market result.
        result[pair] = {"mark": (bid + ask) / 2, "source": url,
                        "observed_at": exchange_at.isoformat().replace("+00:00", "Z"),
                        "collected_at": collected.isoformat().replace("+00:00", "Z"),
                        "raw_sha256": sha256(raw)}
    return result


def collect_native(state, binding, *, limit=5000):
    """Consistent bounded SELECTs only. No ORM imports, no trading DB writes."""
    # This function is also frozen alone by build_input_support.
    feedback_table_source_bytes = 2_000_000
    state = Path(state)
    from executor.execution_environment import database_name,order_id_valid
    db = state / database_name(binding)
    if (db.is_symlink() or not db.is_file()
            or not stat.S_ISREG(db.lstat().st_mode) or db.stat().st_nlink != 1
            or db.stat().st_size > 160_000_000):
        raise ContractError("native_dryrun_database_unavailable")
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=5)) as c:
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA query_only=ON")
        c.execute("PRAGMA trusted_schema=OFF")
        c.set_progress_handler(lambda: 1, 2_000_000)
        c.execute("BEGIN")
        for table in ("trades", "orders"):
            schema = c.execute("SELECT type,rootpage,sql FROM sqlite_schema WHERE name=?", (table,)).fetchone()
            if (schema is None or schema[0] != "table" or schema[1] <= 0
                    or not schema[2].lstrip().upper().startswith("CREATE TABLE")):
                raise ContractError("native_ordinary_tables_required")
        trades = [dict(r) for r in c.execute("SELECT * FROM trades LIMIT ?", (limit + 1,))]
        orders = [dict(r) for r in c.execute("SELECT * FROM orders LIMIT ?", (limit + 1,))]
    if len(trades) > limit or len(orders) > limit:
        raise ContractError("native_collection_capacity_no_truncation")
    by_trade = {r["id"]: r for r in trades}
    if (len(by_trade) != len(trades) or any(r["strategy"] != binding["strategy_class"]
            or r["pair"] not in binding["pairs"] for r in trades)):
        raise ContractError("native_trade_binding")
    events = []
    for order in orders:
        trade = by_trade.get(order["ft_trade_id"])
        if (trade is None or order["ft_pair"] != trade["pair"]
                or not order_id_valid(str(order["order_id"]),binding['mode'])
                or _decimal(order.get("filled")) < 0):
            raise ContractError("native_order_binding")
        events.append({"pair": order["ft_pair"], "order_id": str(order["order_id"]),
                       "trade_id": int(order["ft_trade_id"]), "status": order["status"],
                       "filled": str(_decimal(order.get("filled"))),
                       "order_at": str(order.get("order_date", "UNKNOWN"))})
    completed_rounds = 0
    filled_positions = {}
    for trade in trades:
        relevant = [o for o in orders if o["ft_trade_id"] == trade["id"]]
        entry_side = "sell" if trade.get("is_short") else "buy"
        entered = sum((_decimal(o.get("filled")) for o in relevant if o.get("ft_order_side") == entry_side), Decimal(0))
        exited = sum((_decimal(o.get("filled")) for o in relevant if o.get("ft_order_side") != entry_side), Decimal(0))
        remaining = entered - exited
        tolerance = max(Decimal("0.00000001"), entered * Decimal("0.000001"))
        if remaining < -tolerance or (not trade["is_open"] and abs(remaining) > tolerance):
            raise ContractError("native_filled_position_mismatch")
        # FT deliberately excludes open orders from Trade.amount/recalc. Derive
        # pending fills without rewriting its ORM rows or the raw snapshot hash.
        pending_filled = any(o['ft_is_open'] and _decimal(o.get('filled')) > 0 for o in relevant)
        finalized = sum((_decimal(o.get('filled')) * (1 if o.get('ft_order_side') == entry_side else -1)
                         for o in relevant if not o['ft_is_open']), Decimal(0))
        if trade['is_open'] and _decimal(trade['amount']) < 0:
            raise ContractError('native_filled_position_mismatch')
        if trade['is_open'] and entered > 0 and abs(remaining - _decimal(trade['amount'])) > tolerance:
            if not pending_filled or abs(finalized - _decimal(trade['amount'])) > tolerance:
                raise ContractError('native_filled_position_mismatch')
        quantity = cost = realized = entry_value = exit_value = Decimal(0)
        ordered = sorted(enumerate(relevant), key=lambda item: (str(item[1].get('order_date') or ''), item[1].get('id', item[0])))
        for _, order in ordered:
            fill, requested = _decimal(order.get('filled')), _decimal(order.get('amount'))
            if not 0 <= fill <= requested or bool(order['ft_is_open']) != (order['status'] == 'open'):
                raise ContractError('native_order_binding')
            if not fill:
                continue
            fill_price = order.get('average') if order.get('average') is not None else order.get('price')
            if fill_price is None and not pending_filled:
                fill_price = trade.get('open_rate')  # Preserve strict terminal aggregate compatibility.
            price = _decimal(fill_price)
            side = order.get('ft_order_side')
            if price <= 0 or side not in (entry_side, 'buy' if entry_side == 'sell' else 'sell', 'stoploss'):
                raise ContractError('native_order_binding')
            if side == entry_side:
                quantity += fill
                cost += fill * price
                entry_value += fill * price
            else:
                if quantity <= 0 or fill > quantity + tolerance:
                    raise ContractError('native_filled_position_mismatch')
                average = cost / quantity
                realized += (average - price if trade.get('is_short') else price - average) * fill
                cost -= average * fill
                quantity -= fill
                exit_value += fill * price
        leverage = _decimal(trade.get('leverage', 1))
        if leverage <= 0:
            raise ContractError('native_position_leverage')
        filled_positions[str(trade['id'])] = dict(amount=str(max(Decimal(0), quantity)),
            open_rate=str(cost / quantity if quantity > tolerance else 0),
            margin=str(max(Decimal(0), cost) / leverage), pending_filled=bool(pending_filled),
            realized_gross=str(realized), entry_value=str(entry_value), exit_value=str(exit_value))
        if not trade["is_open"] and entered > 0 and exited > 0 and abs(remaining) <= tolerance:
            completed_rounds += 1
    snapshot = {"trades": trades, "orders": orders}
    snapshot_sha = sha256(_json(snapshot))
    # Binding DB is produced by trusted engine hooks, never substituted orders.
    signal_map = {}
    entry_request_originals = []
    entry_request_evidence_status, entry_request_evidence_reason = 'UNKNOWN', 'NO_ENTRY_GUARD_DB'
    entry_request_missing = []
    signal_db = state / "entry_attempts.sqlite3"
    if signal_db.exists() and not signal_db.is_symlink():
        with closing(sqlite3.connect(signal_db.as_uri() + "?mode=ro", uri=True, timeout=5)) as c:
            c.execute("PRAGMA query_only=ON")
            c.execute("PRAGMA trusted_schema=OFF")
            c.set_progress_handler(lambda: 1, 2_000_000)
            for pair, oid, signal, kind in c.execute("SELECT pair,order_id,signal_at,kind FROM order_bindings LIMIT ?", (limit + 1,)):
                signal_map[(pair, oid)] = (signal, kind)
            # Optional input evidence never changes the native trading snapshot.
            order_pairs = {(o['ft_pair'], str(o['order_id'])) for o in orders}
            required = {(pair, oid): signal for (pair, oid), (signal, kind) in signal_map.items()
                        if kind == 'ENTRY' and (pair, oid) in order_pairs}
            found = set()
            def unique_fields(rows):
                value = {}
                for key, item in rows:
                    if key in value:
                        raise ValueError('entry_request_duplicate_key')
                    value[key] = item
                return value
            try:
                if not required:
                    entry_request_evidence_reason = 'NO_BOUND_ENTRY_REQUESTS'
                elif c.execute("SELECT 1 FROM sqlite_schema WHERE name='account_native_requests' AND type='table'").fetchone() is None:
                    entry_request_evidence_reason = 'NO_ACCOUNT_NATIVE_REQUESTS_TABLE'
                else:
                    budget = max(0, feedback_table_source_bytes - len(_json(snapshot)))
                    used = 2
                    for (pair, oid), signal_at in sorted(required.items()):
                        rows = c.execute("SELECT client_id,body FROM account_native_requests WHERE order_id=? AND json_extract(body,'$.pair')=? AND json_extract(body,'$.run_id')=? AND json_extract(body,'$.package_sha256')=?", (oid, pair, binding['run_id'], binding['package_sha256'])).fetchall()
                        for client, body in rows:
                            if type(body) is not str:
                                raise ValueError('entry_request_original_text')
                            original = json.loads(body, object_pairs_hook=unique_fields)
                            expected = dict(pair=pair, run_id=binding['run_id'], package_sha256=binding['package_sha256'],
                                            intent_id=client, client_order_id=client, strategy_id=binding['strategy_class'])
                            if (type(original) is not dict or any(original.get(k) != v for k, v in expected.items())
                                    or utc(original['signal_at']) != utc(signal_at)):
                                raise ValueError('entry_request_original_binding')
                            item = dict(pair=pair, order_id=oid, client_id=client, body=body,
                                        body_sha256=sha256(body.encode()))
                            used += len(_json(item)) + 1
                            if used > budget:
                                raise ValueError('entry_request_source_budget')
                            entry_request_originals.append(item)
                            found.add((pair, oid))
                    entry_request_evidence_status = 'AVAILABLE' if found == set(required) else 'PARTIAL' if found else 'UNKNOWN'
                    entry_request_evidence_reason = None if found == set(required) else 'ENTRY_REQUEST_ORIGINAL_MISSING'
            except Exception as exc:
                entry_request_originals, found = [], set()
                entry_request_evidence_status, entry_request_evidence_reason = 'UNKNOWN', type(exc).__name__
            entry_request_missing = [dict(pair=p, order_id=o) for p, o in sorted(set(required) - found)]
        if len(signal_map) > limit:
            raise ContractError("signal_collection_capacity_no_truncation")
    for event in events:
        event["signal_at"], event["kind"] = signal_map.get((event["pair"], event["order_id"]), ("UNKNOWN", "UNKNOWN"))
        event.update({"package_sha256": binding["package_sha256"], "run_id": binding["run_id"],
                      "strategy_class": binding["strategy_class"], "snapshot_sha256": snapshot_sha})
    return {"trades": trades, "orders": orders, "events": events, "snapshot_sha256": snapshot_sha,
            "entry_request_originals": entry_request_originals,
            "entry_request_evidence_status": entry_request_evidence_status,
            "entry_request_evidence_reason": entry_request_evidence_reason,
            "entry_request_missing": entry_request_missing,
            "filled_positions": filled_positions, "filled_positions_sha256": sha256(_json(filled_positions)),
            "closed_trades": sum(not bool(t["is_open"]) for t in trades), "completed_rounds": completed_rounds,
            "canceled_orders": sum(str(o["status"]) == "canceled" for o in orders),
            "source": "native_freqtrade_sqlite_readonly", "qualification": "NOT_EVALUATED"}


def risk_control(snapshot, quotes, binding, previous=None, *, now=None):
    """Freeze UTC day baseline/peak; include remaining fees/funding/unrealized."""
    now = now or datetime.now(timezone.utc)
    if binding.get('mode')=='LIVE':
        # The same observer replaces these unknowns with the independently
        # fetched venue source before committing any usable entry control.
        return {'schema_version':1,'package_sha256':binding['package_sha256'],'run_id':binding['run_id'],
            'observed_at':now.isoformat().replace('+00:00','Z'),
            'valid_until':(now+timedelta(seconds=15)).isoformat().replace('+00:00','Z'),
            'risk_date':now.date().isoformat(),'equity':'UNKNOWN','day_start_equity':'UNKNOWN','peak_equity':'UNKNOWN',
            'day_halt':False,'drawdown_halt':False,'reconciliation':'WAIT_LIVE_ACCOUNT_SOURCE',
            'new_entries_allowed':False,'live_candidate_entry_eligible':utc(binding['expires_at'])>now,'snapshot_sha256':snapshot['snapshot_sha256'],
            'market_sha256':sha256(_json({p:{k:str(v)for k,v in q.items()}for p,q in quotes.items()}))}
    from executor.position_policy import is_dynamic,LEGACY_POLICY
    dynamic=is_dynamic(binding)
    seed=Decimal(binding.get('account_gate_scope',{}).get('simulation_wallet',LEGACY_POLICY['capital_usdt']))
    equity = seed
    for t in snapshot["trades"]:
        if not (1 <= _decimal(t.get("leverage", 1)) and (dynamic or _decimal(t.get("leverage", 1)) <= Decimal(binding["leverage_max"]))):
            raise ContractError("native_position_leverage")
        if not t["is_open"]:
            equity += _decimal(t.get("close_profit_abs"))
            continue
        entry_side = "sell" if t.get("is_short") else "buy"
        if not any(o["ft_trade_id"] == t["id"] and o.get("ft_order_side") == entry_side
                   and _decimal(o.get("filled")) > 0 for o in snapshot["orders"]):
            continue  # Unfilled request is not an owned position or profit.
        position = snapshot.get('filled_positions', {}).get(str(t['id']))
        if position is None and any(o['ft_trade_id'] == t['id'] and o['ft_is_open']
                and _decimal(o.get('filled')) > 0 for o in snapshot['orders']):
            raise ContractError('native_filled_position_mismatch')
        amount, opened = (_decimal(position['amount']), _decimal(position['open_rate'])) if position else (
            _decimal(t['amount']), _decimal(t['open_rate']))
        q = quotes[t["pair"]]
        if abs((now - utc(q["observed_at"])).total_seconds()) > 20:
            raise ContractError("independent_market_stale")
        mark = _decimal(q["mark"])
        gross = (opened - mark if t.get("is_short") else mark - opened) * amount
        if position and position['pending_filled']:
            # The ORM also defers partial-exit realized profit; account for all
            # filled cashflows once, plus the remaining position's exit fee.
            equity += gross + _decimal(position['realized_gross'])
            equity -= _decimal(position['entry_value']) * _decimal(t.get('fee_open'))
            equity -= (_decimal(position['exit_value']) + mark * amount) * _decimal(t.get('fee_close'))
            equity += _decimal(t.get('funding_fees'))
        else:
            equity += gross - opened * amount * _decimal(t.get("fee_open")) - mark * amount * _decimal(t.get("fee_close"))
            equity += _decimal(t.get("funding_fees")) + _decimal(t.get("realized_profit"))
    for pair in binding["pairs"]:
        if pair not in quotes or abs((now - utc(quotes[pair]["observed_at"])).total_seconds()) > 20:
            raise ContractError("independent_market_unavailable")
    day = now.date().isoformat()
    prior = previous or {}
    day_base = _decimal(prior["day_start_equity"]) if prior.get("risk_date") == day else equity
    peak = max(equity, _decimal(prior.get("peak_equity", seed)))
    day_halt = False if dynamic else (prior.get("day_halt") is True and prior.get("risk_date") == day) or equity <= day_base * Decimal("0.95")
    dd_halt = prior.get("drawdown_halt") is True or equity <= peak * (1-Decimal(binding.get('account_gate_scope',{}).get('account_policy',LEGACY_POLICY)['drawdown_fraction']))
    allowed = not day_halt and not dd_halt and utc(binding["expires_at"]) > now
    return {"schema_version": 1, "package_sha256": binding["package_sha256"], "run_id": binding["run_id"],
            "observed_at": now.isoformat().replace("+00:00", "Z"),
            "valid_until": (now + timedelta(seconds=15)).isoformat().replace("+00:00", "Z"),
            "risk_date": day, "equity": str(equity), "day_start_equity": str(day_base),
            "peak_equity": str(peak), "day_halt": bool(day_halt), "drawdown_halt": bool(dd_halt),
            "reconciliation": "PASS", "new_entries_allowed": bool(allowed),
            "snapshot_sha256": snapshot["snapshot_sha256"],
            "market_sha256": sha256(_json({p: {k: str(v) for k, v in q.items()} for p, q in quotes.items()}))}


class DockerSupervisor:
    """Actual narrow local actuator; tests inject a fake Docker client.

    Main's preflight must prove the fixed egress network and quota mount. This
    actuator verifies Docker inspect controls and never installs/pulls an image.
    """
    def __init__(self, consumer: Consumer, limits: Limits, docker="/usr/bin/docker"):
        if docker != "/usr/bin/docker":
            raise ContractError("fixed_docker_binary")
        self.consumer, self.limits, self.docker = consumer, limits, docker

    def _docker(self, args):
        result = subprocess.run([self.docker] + args, check=False, capture_output=True,
                                timeout=30, env={"PATH": "/usr/bin:/bin", "HOME": "/nonexistent", "LANG": "C.UTF-8"})
        if len(result.stdout) > 1_000_000 or len(result.stderr) > 50_000:
            raise ContractError("docker_response_limit")
        return result

    def _inspect(self, name):
        r = self._docker(["inspect", "--type", "container", name])
        if r.returncode:
            if b"No such" in r.stderr:
                return None
            raise ContractError("docker_inspect_failed")
        rows = json.loads(r.stdout)
        if type(rows) is not list or len(rows) != 1:
            raise ContractError("docker_inspect_shape")
        return rows[0]

    def _verify_container(self, row, record, plan):
        h, c = row["HostConfig"], row["Config"]
        labels = c.get("Labels", {})
        if (c["Image"] != self.limits.image or c.get("User") != f"{UID}:{UID}"
                or c.get("Entrypoint") != [self.limits.python_entry]
                or c.get("Cmd") != ["-B", "/input/qf_runtime_bootstrap.py"]
                or labels.get("qf.package") != record["package_sha256"] or labels.get("qf.run") != record["run_id"]
                or h.get("Privileged") or not h.get("ReadonlyRootfs")
                or "ALL" not in h.get("CapDrop", []) or h.get("CapAdd")
                or h.get("Devices") or h.get("DeviceRequests")
                or "no-new-privileges:true" not in h.get("SecurityOpt", [])
                or h.get("NetworkMode") != NETWORK or h.get("PidMode") != ""
                or h.get("Memory") != self.limits.memory_bytes or h.get("MemorySwap") != self.limits.memory_bytes
                or h.get("PidsLimit") != self.limits.pids or h.get("NanoCpus") != self.limits.cpu_millis * 1_000_000):
            raise ContractError("container_controls_mismatch")
        base = self.consumer.directory / record["package_sha256"]
        expected = {"/input": (str(base / "input"), False), "/state": (str(base / "state"), True),
                    "/control": (str(base / "control"), False)}
        expected.update({dst: (src, False) for src, dst in self.limits.readonly_runtime_mounts})
        actual = {m["Destination"]: (m["Source"], bool(m["RW"])) for m in row["Mounts"] if m["Type"] == "bind"}
        env_names = {x.split("=", 1)[0] for x in c.get("Env", [])}
        allowed_env = {"PATH", "HOME", "LANG", "LC_ALL", "LC_CTYPE", "TZ", "PYTHON_VERSION",
                       "PYTHONUNBUFFERED", "PYTHONDONTWRITEBYTECODE", "GPG_KEY", "PYTHON_PIP_VERSION",
                       "PYTHON_SETUPTOOLS_VERSION", "PYTHON_GET_PIP_URL", "PYTHON_GET_PIP_SHA256"}
        if (actual != expected or env_names - allowed_env
                or any(m["Type"] != "bind" and not (m["Type"] == "tmpfs" and m["Destination"] == "/tmp") for m in row["Mounts"])):
            raise ContractError("container_mounts_mismatch")
        return {"container_id": row["Id"], "running": bool(row["State"]["Running"]),
                "inspect_sha256": sha256(_json(row)), "os_isolation": "DOCKER_INSPECT_CONTROLS_VERIFIED",
                "network_and_quota": "REQUIRE_INDEPENDENT_PREFLIGHT", "package_sha256": record["package_sha256"],
                "run_id": record["run_id"], "plan_sha256": plan["plan_sha256"]}

    def start_or_resume(self, record, *, local_preflight):
        record = self.consumer._authoritative(record)
        plan = self.consumer.container_plan(record, self.limits)
        if sha256(_json(local_preflight)) != self.limits.local_preflight_sha256:
            raise ContractError("preflight_hash_mismatch")
        required = {"network_policy", "image_environment", "quota_mount", "runtime_physical_paths", "uid_permissions", "host_memory_reserve"}
        if (local_preflight.get("run_id") != record["run_id"]
                or utc(local_preflight["valid_until"]) <= datetime.now(timezone.utc)
                or set(local_preflight.get("proofs", {})) != required
                or any(not re.fullmatch(r"[0-9a-f]{64}", v) for v in local_preflight["proofs"].values())):
            raise ContractError("independent_preflight_required")
        base = self.consumer.directory / record["package_sha256"]
        state, control = base / "state", base / "control"
        # This candidate supports a dedicated persistent ext4/xfs quota mount.
        # Plain bind directories and tmpfs do not satisfy bounded restart state.
        if not os.path.ismount(state) or os.statvfs(state).f_blocks * os.statvfs(state).f_frsize > self.limits.state_bytes:
            raise ContractError("persistent_state_hard_bound_not_proven")
        mount_row = next((x.split(" - ", 1)[1].split()[0] for x in Path("/proc/self/mountinfo").read_text().splitlines()
                          if x.split(" - ", 1)[0].split()[4] == str(state)), None)
        if mount_row not in ("ext4", "xfs"):
            raise ContractError("persistent_state_filesystem_required")
        control.mkdir(mode=0o755, exist_ok=True)
        if control.is_symlink():
            raise ContractError("control_directory_symlink")
        bootstrap = Path(__file__).with_name("freqtrade_bootstrap.py").read_bytes()
        target = base / "input/qf_runtime_bootstrap.py"
        if not target.exists():
            _write(target, bootstrap)
        elif target.is_symlink() or target.read_bytes() != bootstrap:
            raise ContractError("trusted_bootstrap_source_changed")
        name = "qf-" + record["run_id"]
        # Lock spans inspect/create/status commit, preventing competing starts.
        with open(self.consumer.directory / "single_bot.lock", "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            with self.consumer.connect() as c:
                other = c.execute("SELECT run_id FROM runs WHERE status='RUNNING' AND run_id<>?", (record["run_id"],)).fetchone()
                if other:
                    raise ContractError("single_bot_slot_occupied")
            row = self._inspect(name)
            if row is None or not row["State"]["Running"]:
                total, available = _host_memory()
                if available - self.limits.memory_bytes < total // 4:
                    raise ContractError("host_memory_reserve_below_25_percent")
            if row is None:
                os.chown(state, UID, UID)
                args = plan["argv"][1:]
                index = args.index("--entrypoint")
                args[index:index] = ["--label", "qf.package=" + record["package_sha256"], "--label", "qf.run=" + record["run_id"],
                    "--mount", f"type=bind,src={control},dst=/control,readonly,bind-propagation=rprivate"]
                image_index = args.index(self.limits.image)
                args[image_index + 1:] = ["-B", "/input/qf_runtime_bootstrap.py"]
                r = self._docker(args)
                if r.returncode:
                    raise ContractError("container_start_failed_no_retry")
                row = self._inspect(name)
            else:
                self._verify_container(row, record, plan)
                if not row["State"]["Running"]:
                    r = self._docker(["start", row["Id"]])
                    if r.returncode:
                        raise ContractError("container_resume_failed_no_retry")
                    row = self._inspect(name)
            result = self._verify_container(row, record, plan)
            with self.consumer.connect() as c:
                c.execute("UPDATE runs SET status='RUNNING' WHERE digest=?", (record["package_sha256"],))
            return result

    def observe_once(self, record, *, quote_source=public_quotes):
        record = self.consumer._authoritative(record)
        base = self.consumer.directory / record["package_sha256"]
        gate = base / "control/entry_gate.json"
        prior = json.loads(gate.read_bytes()) if gate.exists() else None
        try:
            loaded = json.loads((base / "state/loaded_runtime.json").read_bytes())
            heartbeat = json.loads((base / "state/guardian_heartbeat.json").read_bytes())
            if (any(loaded.get(k) != record[k] for k in ("run_id", "package_sha256", "strategy_class", "strategy_sha256", "params_sha256"))
                    or loaded.get("freqtrade_version") != "2026.9" or loaded.get("dry_run") is not True
                    or loaded.get("exchange_credentials_present") is not False
                    or heartbeat.get("run_id") != record["run_id"]
                    or abs((datetime.now(timezone.utc) - utc(heartbeat["at"])).total_seconds()) > 30):
                raise ContractError("loaded_runtime_not_fresh_or_bound")
            snapshot = collect_native(base / "state", record)
            value = risk_control(snapshot, quote_source(record["pairs"]), record, prior)
            # Preserve actual sampled transitions; a terminal CANCELED row alone
            # is not proof we observed an open pending order beforehand.
            for e in snapshot["events"]:
                if e["status"] not in ("open", "closed", "canceled", "expired", "rejected"):
                    raise ContractError("native_order_status_unknown")
                dt = datetime.fromisoformat(e["order_at"])
                # 2026.9 native Order.order_date_utc attaches UTC to SQLite's
                # timezone-less order_date. This follows that declared mapping.
                dt = dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
                self.consumer.bind_order(record, pair=e["pair"], order_id=e["order_id"], trade_id=e["trade_id"],
                    status=e["status"], signal_at=e["signal_at"], order_at=dt.isoformat().replace("+00:00", "Z"),
                    snapshot_sha256=e["snapshot_sha256"])
            states = {}
            with self.consumer.connect() as c:
                bodies = c.execute("SELECT body FROM order_events WHERE run_id=? LIMIT 5001", (record["run_id"],)).fetchall()
            if len(bodies) > 5000:
                raise ContractError("order_observation_capacity_no_truncation")
            for (raw,) in bodies:
                e = json.loads(raw)
                states.setdefault((e["pair"], e["order_id"]), set()).add(e["status"])
            snapshot["observed_open_then_canceled"] = sum({"open", "canceled"}.issubset(s) for s in states.values())
            fs = os.statvfs(base / "state")
            if fs.f_bavail * fs.f_frsize < max(8_000_000, self.limits.state_bytes // 4):
                value["new_entries_allowed"] = False
                value["capacity_blocker"] = "state_reserve_below_25_percent"
            total, available = _host_memory()
            if available < total // 4:
                value["new_entries_allowed"] = False
                value["capacity_blocker"] = "host_memory_reserve_below_25_percent"
        except Exception as error:
            # No fail-open, no killing the bot or forgetting existing positions.
            now = datetime.now(timezone.utc)
            # Bounded public reason codes only; arbitrary exception text may
            # contain private paths or runtime values and must not be exposed.
            if isinstance(error, ContractError) and str(error) in PUBLIC_OBSERVATION_REASONS:
                reason = str(error)
            elif isinstance(error, FileNotFoundError):
                reason = "native_runtime_evidence_missing"
            elif isinstance(error, (json.JSONDecodeError, UnicodeError)):
                reason = "native_runtime_evidence_invalid"
            elif isinstance(error, sqlite3.Error):
                reason = "native_ledger_unavailable"
            else:
                reason = "native_observation_failed"
            value = {"schema_version": 1, "package_sha256": record["package_sha256"], "run_id": record["run_id"],
                     "observed_at": now.isoformat().replace("+00:00", "Z"),
                     "valid_until": (now + timedelta(seconds=15)).isoformat().replace("+00:00", "Z"),
                     "equity": str((prior or {}).get("equity", "500")),
                     "day_start_equity": str((prior or {}).get("day_start_equity", "500")),
                     "peak_equity": str((prior or {}).get("peak_equity", "500")),
                     "risk_date": (prior or {}).get("risk_date", now.date().isoformat()),
                     "day_halt": (prior or {}).get("day_halt", False), "drawdown_halt": (prior or {}).get("drawdown_halt", False),
                     "reconciliation": "UNKNOWN_OR_FAILED", "new_entries_allowed": False,
                     "reason": reason, "fault_at": now.isoformat().replace("+00:00", "Z"),
                     "fault_source": "native_runtime_collector"}
            snapshot = None
        _atomic(gate, value)
        return {"control": value, "native_snapshot": snapshot, "live": False, "stage_promotion": "NOT_PERFORMED"}

    def serve(self, record, stop_event, *, local_preflight):
        """Root service calls this after start; no LLM per package/iteration."""
        base = self.consumer.directory / record["package_sha256"]
        fault = base / "control/supervisor_fault.json"
        old = json.loads(fault.read_bytes()) if fault.exists() else {}
        preflight_sha = sha256(_json(local_preflight))
        failures = 2 if old.get("start_branch_paused") and old.get("preflight_sha256") == preflight_sha else 0
        last_reason = old.get("reason")
        while not stop_event.is_set():
            try:
                row = self._inspect("qf-" + record["run_id"])
                if row is None or not row["State"]["Running"]:
                    if failures >= 2:
                        # Read-only inspect may detect external recovery; no
                        # repeated mutation under unchanged failed conditions.
                        stop_event.wait(5)
                        continue
                    self.start_or_resume(record, local_preflight=local_preflight)
                else:
                    self._verify_container(row, self.consumer._authoritative(record),
                                           self.consumer.container_plan(record, self.limits))
                self.observe_once(record)
                failures, last_reason = 0, None
            except Exception as e:
                # One bounded current fault projection, not a retry-log storm.
                reason = str(e) if isinstance(e, ContractError) and re.fullmatch(r"[a-z0-9_]{1,80}", str(e)) else "supervisor_exception"
                failures = failures + 1 if last_reason == reason else 1
                last_reason = reason
                old = json.loads(fault.read_bytes()) if fault.exists() else {}
                if old.get("reason") != reason or (failures == 2 and not old.get("start_branch_paused")):
                    _atomic(fault, {"reason": reason, "at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                                    "run_id": record["run_id"], "new_entries_allowed": False,
                                    "start_branch_paused": failures >= 2, "preflight_sha256": preflight_sha})
            stop_event.wait(5)


def main():
    """Fixed local service entry: no remote command or arbitrary path option.

    Main first supplies one protected runtime config for the selected package.
    This first-bot slice deliberately does not switch/retire strategies itself.
    """
    root = Path("/opt/quant-fabric")
    config_path = root / "09_configs/research_executor_v1/runtime.json"
    if os.geteuid() != 0 or config_path.is_symlink():
        raise ContractError("protected_main_runtime_config_required")
    st = config_path.stat()
    if st.st_uid != 0 or st.st_mode & 0o077 or st.st_size > 50_000:
        raise ContractError("protected_main_runtime_config_required")
    cfg = json.loads(config_path.read_bytes())
    if set(cfg) != {"selected_package_sha256", "limits", "preflight"}:
        raise ContractError("runtime_config_fields")
    from executor.intake_v1 import Intake
    intake = Intake(root / "14_ledgers/research_intake_v1")
    consumer = Consumer(intake, root / "14_ledgers/research_consumer_v1")
    record = consumer.prepare(cfg["selected_package_sha256"])
    supervisor = DockerSupervisor(consumer, Limits(**cfg["limits"]))
    supervisor.start_or_resume(record, local_preflight=cfg["preflight"])
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    supervisor.serve(record, stop, local_preflight=cfg["preflight"])


if __name__ == "__main__":
    main()
