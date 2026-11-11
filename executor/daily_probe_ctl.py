"""Private control-plane candidate; delegates all order work to the native writer.

R39 uses an explicit USER_RUN or FREQTRADE_NATIVE observation backend.
LIVE uses the native shared account writer and its protected readiness record.
No exchange keys are read by this CLI; TEST is never native strategy proof.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal as D, ROUND_CEILING
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import stat
from typing import Protocol
from zoneinfo import ZoneInfo
from executor.position_policy import is_dynamic,LEGACY_POLICY

PAIR = "ETH/USDT:USDT"
PAIRS = (PAIR, "BNB/USDT:USDT")
WINDOW = {"first_date_jst": "2026-10-24", "last_date_jst": "2026-10-30",
          "slot_jst": "09:00", "slot_utc": "00:00", "timezone": "Asia/Tokyo",
          "entry_window_s": 120, "max_hold_s": 120,
          "valid_from": "2026-10-24T00:00:00Z", "valid_until": "2026-10-31T00:00:00Z"}
JST = ZoneInfo("Asia/Tokyo")
TERMINAL = {"COMPLETE", "MISSED", "SKIPPED", "REJECTED"}
SETTLED = {"FILLED", "CANCELED", "REJECTED", "EXPIRED"}


class Blocked(ValueError):
    pass


class Incompatible(Blocked):
    """An explicit public market/quantity incompatibility, never I/O unknown."""


def dec(v):
    n = D(str(v))
    if not n.is_finite():
        raise Blocked("nonfinite_number")
    return n


def utc(v):
    t = datetime.fromisoformat(v.replace("Z", "+00:00")) if isinstance(v, str) else v
    if t.tzinfo is None:
        raise Blocked("timezone_required")
    return t.astimezone(timezone.utc)


def stamp(t):
    return utc(t).isoformat().replace("+00:00", "Z")


def encoded(v):
    return json.dumps(v, sort_keys=True, separators=(",", ":"), allow_nan=False)


def business_day(t):
    return (utc(t).astimezone(JST) - timedelta(hours=7)).date().isoformat()


def next_slot(now, slot="09:00"):
    """Strictly future: enabling at a slot never causes immediate catch-up."""
    h, m = map(int, slot.split(":"))
    local = utc(now).astimezone(JST)
    candidate = local.replace(hour=h, minute=m, second=0, microsecond=0)
    if candidate <= local:
        candidate += timedelta(days=1)
    return candidate.astimezone(timezone.utc)


def minimum_order(price, filters, capital, leverage, available, *, target_notional=0):
    """Smallest quantity satisfying both current LOT/MARKET_LOT filters.

    This is a requested maximum stake for the native engine, not a fill. The
    native writer must repeat market/risk checks at its final create_order gate.
    """
    price, capital, available = map(dec, (price, capital, available))
    if price <= 0 or not 0 < capital <= 500 or type(leverage) is not int or leverage != 1:
        raise Blocked("capital_price_or_leverage")
    lots = [x for x in filters if x["filterType"] in ("LOT_SIZE", "MARKET_LOT_SIZE")]
    steps = [dec(x["stepSize"]) for x in lots if dec(x["stepSize"]) > 0]
    if not steps or any(s.as_tuple().exponent < -18 for s in steps):
        raise Blocked("market_step_missing_or_excess_precision")
    precision = max(max(0, -s.as_tuple().exponent) for s in steps)
    scale = 10 ** precision
    step = D(math.lcm(*(int(s * scale) for s in steps))) / scale
    minimum = max([dec(x["minQty"]) for x in lots] + [step,dec(target_notional)/price])
    ceilings = []
    for f in filters:
        if f["filterType"] in ("MIN_NOTIONAL", "NOTIONAL"):
            minimum = max(minimum, dec(f.get("notional", f.get("minNotional", "0"))) / price)
            if f.get("maxNotional") is not None:
                ceilings.append(dec(f["maxNotional"]))
    amount = (minimum / step).to_integral_value(rounding=ROUND_CEILING) * step
    notional = amount * price
    if any(not dec(f["minQty"]) <= amount <= dec(f["maxQty"]) for f in lots):
        raise Blocked("minimum_quantity_exceeds_filter")
    if (notional > D("50") or notional / leverage > min(capital, available)
            or any(notional > cap for cap in ceilings)):
        raise Blocked("minimum_exceeds_owner_or_balance_cap")
    return {"amount": str(amount), "notional": str(notional), "margin": str(notional / leverage)}


class NativeWriter(Protocol):
    """Existing Freqtrade writer only; test implementation is not runtime proof.

    observe() must obtain fresh account/order/position evidence and look up every
    controller request identity before any mutation; native order IDs remain original. enter_once/exit_once persist
    native intent first and must never repost an ambiguous ID. cancel_once uses
    the same existing entry order; UNKNOWN is retained until reconciliation.
    Native writer owns all account/pair orders, including economic strategies,
    and must enforce the same shared reservation ledger at final create_order.
    """
    def observe(self, *, pair: str, client_ids: list[str]) -> dict: ...
    def enter_once(self, *, client_id: str, pair: str, amount: str,
                   max_notional: str, leverage: int, direction: str) -> dict: ...
    def cancel_once(self, *, client_id: str, pair: str) -> dict: ...
    def exit_once(self, *, client_id: str, pair: str, amount: str,
                  reduce_only: bool) -> dict: ...


def validate_config(config):
    required = {"schema_version", "pair", "direction", "slot_jst", "entry_window_s", "max_hold_s",
                "capital_usdt", "leverage", "account_id", "writer_id", "native_run_id", "mode", "window", "default_enabled"}
    dynamic=is_dynamic(config)
    if dynamic:required.add('account_policy')
    if (set(config) != required or type(config["schema_version"]) is not int or config["schema_version"] != 1
            or (not dynamic and config["pair"] != PAIR) or config["direction"] != "long"
            or config["mode"] not in ("TEST", "LIVE")
            or config["default_enabled"] is not False
            or type(config["window"]) is not dict or set(config["window"]) != set(WINDOW)
            or config["slot_jst"] != config["window"]["slot_jst"]
            or config["entry_window_s"] != config["window"]["entry_window_s"]):
        raise Blocked("fixed_config_fields_or_pair")
    if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", config["slot_jst"]):
        raise Blocked("slot_jst")
    if not all(re.fullmatch(r"[A-Za-z0-9_-]{1,80}", config[k]) for k in ("account_id", "writer_id", "native_run_id")):
        raise Blocked("protected_native_identity_required")
    if (type(config["entry_window_s"]) is not int or not 1 <= config["entry_window_s"] <= 300
            or type(config["window"]["max_hold_s"]) is not int
            or not 1 <= config["window"]["max_hold_s"] <= WINDOW["max_hold_s"]
            or type(config["max_hold_s"]) is not int or not 1 <= config["max_hold_s"] <= config["window"]["max_hold_s"]
            or (not dynamic and (not 0 < dec(config["capital_usdt"]) <= dec(LEGACY_POLICY["capital_usdt"])
                or type(config["leverage"]) is not int or config["leverage"] != 1))
            or (dynamic and (config["capital_usdt"]!="ACCOUNT" or config["leverage"]!="DYNAMIC"))):
        raise Blocked("fixed_limits")
    window=config["window"]
    try:
        first,last=(date.fromisoformat(window[k]) for k in ("first_date_jst","last_date_jst"))
        hour,minute=map(int,config["slot_jst"].split(":"))
        start=datetime.combine(first,datetime.min.time(),JST).replace(hour=hour,minute=minute)
        end=datetime.combine(last+timedelta(days=1),datetime.min.time(),JST).replace(hour=hour,minute=minute)
        if (first.isoformat()!=window["first_date_jst"] or last.isoformat()!=window["last_date_jst"]
                or last<first or window["timezone"]!="Asia/Tokyo"
                or window["slot_utc"]!=utc(start).strftime("%H:%M")
                or utc(window["valid_from"])!=utc(start) or utc(window["valid_until"])!=utc(end)):
            raise Blocked("frozen_window_fields")
    except (TypeError,ValueError,OverflowError) as error:
        raise Blocked("frozen_window_fields") from error


class Controller:
    def __init__(self, db, config, *, execution_path="USER_RUN"):
        self.db = Path(db).absolute()
        self.cfg = json.loads(encoded(config))
        validate_config(config)
        self.fingerprint = hashlib.sha256(encoded(config).encode()).hexdigest()
        if execution_path not in ("USER_RUN", "FREQTRADE_NATIVE"):
            raise Blocked("unknown_execution_path")
        self.execution_path = execution_path
        native = execution_path == "FREQTRADE_NATIVE"
        if native and not self.db.is_file():
            raise Blocked("existing_native_control_ledger_required")
        expected = "entry_attempts.sqlite3" if native else "paper.sqlite3" if config["mode"] == "TEST" else "live.sqlite3"
        if self.db.name != expected:
            raise Blocked("mode_specific_ledger_name_required")
        if self.db.is_symlink() or self.db.parent.resolve() != self.db.parent:
            raise Blocked("physical_existing_live_ledger_required")
        self.db.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if self.db.parent.stat().st_mode & 0o077:
            raise Blocked("owner_only_ledger_directory_required")
        # Namespaced tables reuse the selected mode's execution ledger.
        # This is not evidence that other LIVE writers share the gate.
        with self.locked() as c:
            identity = encoded({"mode": config["mode"], "account_id": config["account_id"],
                                "writer_id": config["writer_id"], "execution_path": self.execution_path})
            tables = {row[0] for row in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if native and not {"signals", "order_bindings"} <= tables:
                raise Blocked("existing_native_guard_schema_required")
            previous = c.execute("SELECT body FROM diagnostic_ledger_identity WHERE id=1").fetchone() if "diagnostic_ledger_identity" in tables else None
            if previous and previous[0] != identity:
                raise Blocked("TEST_LIVE_or_account_ledger_identity_mismatch")
            if ("intents" in tables and config["mode"] != "LIVE") or ("paper_state" in tables and config["mode"] != "TEST"):
                raise Blocked("foreign_execution_ledger")
            c.executescript("""
                CREATE TABLE IF NOT EXISTS diagnostic_ledger_identity(id INTEGER PRIMARY KEY CHECK(id=1),body TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS daily_probe_state(id INTEGER PRIMARY KEY CHECK(id=1),body TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS daily_probe_cycles(cycle TEXT PRIMARY KEY,body TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS executor_pair_writers(account TEXT,pair TEXT,writer TEXT NOT NULL,
                    PRIMARY KEY(account,pair));
                CREATE TABLE IF NOT EXISTS executor_reservations(cycle TEXT PRIMARY KEY,account TEXT NOT NULL,
                    pair TEXT NOT NULL,writer TEXT NOT NULL,notional TEXT NOT NULL,margin TEXT NOT NULL);
            """)
            if not previous:
                c.execute("INSERT INTO diagnostic_ledger_identity VALUES(1,?)", (identity,))
            old = c.execute("SELECT body FROM daily_probe_state WHERE id=1").fetchone()
            if not old:
                c.execute("INSERT INTO daily_probe_state VALUES(1,?)", (encoded({"enabled": False,
                    "config_sha256": self.fingerprint, "next_slot": None, "drawdown_halt": False,
                    "day_halt": False, "risk_day": None}),))
            elif json.loads(old[0])["config_sha256"] != self.fingerprint:
                raise Blocked("frozen_configuration_changed")

    @contextmanager
    def locked(self):
        fd = os.open(self.db.with_suffix(self.db.suffix + ".account-writer.lock"),
                     os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
        try:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_uid != os.getuid() or st.st_mode & 0o077:
                raise Blocked("protected_account_lock_required")
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            c = sqlite3.connect(self.db, timeout=2)
            os.chmod(self.db, 0o600)
            try:
                with c:
                    c.execute("BEGIN IMMEDIATE")
                    yield c
            finally:
                c.close()
        finally:
            os.close(fd)

    def state(self, c):
        return json.loads(c.execute("SELECT body FROM daily_probe_state WHERE id=1").fetchone()[0])

    @staticmethod
    def save(c, value):
        c.execute("UPDATE daily_probe_state SET body=? WHERE id=1", (encoded(value),))

    @staticmethod
    def save_cycle(c, value):
        c.execute("INSERT OR REPLACE INTO daily_probe_cycles VALUES(?,?)", (value["cycle"], encoded(value)))

    def enable(self, *, owner_confirm=False, readiness=None, now=None):
        if owner_confirm is not True:
            raise Blocked("owner_confirmation_required")
        now = utc(now or datetime.now(timezone.utc))
        if self.cfg["mode"] == "LIVE" and self.execution_path != "FREQTRADE_NATIVE":
            raise Blocked("LIVE_account_writer_binding_NOT_ESTABLISHED")
        candidate = max(next_slot(now, self.cfg["slot_jst"]), utc(self.cfg["window"]["valid_from"]))
        if candidate >= utc(self.cfg["window"]["valid_until"]):
            raise Blocked("frozen_daily_window_expired")
        r = readiness or {}
        if (r.get("mode") != self.cfg["mode"] or r.get("execution_path") != ("freqtrade_native" if self.execution_path == "FREQTRADE_NATIVE" else "paper_bot")
                or r.get("config_sha256") != self.fingerprint
                or r.get("native_run_id") != self.cfg["native_run_id"]
                or not r.get("receipt_id") or utc(r.get("valid_until", "1970-01-01T00:00:00Z")) <= now):
            raise Blocked("owner_local_TEST_identity_required")
        with self.locked() as c:
            state = self.state(c)
            if state["drawdown_halt"]:
                raise Blocked("drawdown_owner_review_required")
            if not state["enabled"]:
                state.update(enabled=True, next_slot=stamp(candidate),
                             enabled_at=stamp(now), owner_receipt=r["receipt_id"])
            self.save(c, state)
            return {**state, "order_sent": False}

    def disable(self, *, now=None):
        with self.locked() as c:
            state = self.state(c)
            state.update(enabled=False, next_slot=None, disabled_at=stamp(now or datetime.now(timezone.utc)))
            self.save(c, state)
            return {**state, "existing_position_management": "CONTINUE", "order_sent": False}

    def status(self):
        with self.locked() as c:
            return {"state": self.state(c), "cycles": [json.loads(x[0]) for x in
                    c.execute("SELECT body FROM daily_probe_cycles ORDER BY cycle")],
                    "reservations": c.execute("SELECT cycle,notional,margin FROM executor_reservations").fetchall(),
                    "runtime_binding": self.execution_path + "_" + self.cfg["mode"],
                    "mode": self.cfg["mode"], "window": self.cfg["window"], "deployment_eligible": False}

    def _snapshot(self, snapshot, now):
        if (snapshot.get("execution_path") != self.execution_path or snapshot.get("mode") != self.cfg["mode"]
                or (not is_dynamic(self.cfg) and snapshot.get("pair") not in PAIRS)
                or (is_dynamic(self.cfg) and not re.fullmatch(r"[A-Z0-9]{1,32}/USDT:USDT",str(snapshot.get("pair"))))
                or snapshot.get("run_id") != self.cfg["native_run_id"]
                or snapshot.get("writer_id") != self.cfg["writer_id"]
                or snapshot.get("account_id") != self.cfg["account_id"]
                or not 0 <= (now - utc(snapshot["observed_at"])).total_seconds() <= 15):
            raise Blocked("native_observation_not_fresh_or_bound")
        return snapshot

    def _reserve(self, c, run, request, snapshot):
        a, w = self.cfg["account_id"], self.cfg["writer_id"]
        pair = run["pair"]
        row = c.execute("SELECT writer FROM executor_pair_writers WHERE account=? AND pair=?", (a, pair)).fetchone()
        if row and row[0] != w:
            raise Blocked("account_pair_single_writer_conflict")
        c.execute("INSERT OR IGNORE INTO executor_pair_writers VALUES(?,?,?)", (a, pair, w))
        rows = c.execute("SELECT pair,notional,margin FROM executor_reservations WHERE account=?", (a,)).fetchall()
        margin = sum((dec(r[2]) for r in rows), D(0)) + dec(request["margin"])
        same = sum((dec(r[1]) for r in rows if r[0] == pair), D(0)) + dec(request["notional"])
        if ((not is_dynamic(self.cfg) and (margin > min(dec(snapshot["available_usdt"]), dec(self.cfg["capital_usdt"])) or same > D(LEGACY_POLICY["max_pair_notional"])))
                or (is_dynamic(self.cfg) and margin>dec(snapshot["available_usdt"]))):
            raise Blocked("shared_funds_or_pair_cap")
        c.execute("INSERT INTO executor_reservations VALUES(?,?,?,?,?,?)", (run["cycle"], a, pair, w,
                  request["notional"], request["margin"]))

    def tick(self, writer: NativeWriter, *, now=None):
        """One durable step for the reviewed USER_RUN caller, with no timer here.

        Persisted dispatch markers are committed BEFORE invoking native methods.
        Crash/unknown after this point only queries the same ID; never resubmits.
        """
        now = utc(now or datetime.now(timezone.utc))
        dispatch = None
        with self.locked() as c:
            state = self.state(c)
            if now >= utc(self.cfg["window"]["valid_until"]):
                state.update(enabled=False, next_slot=None)
                self.save(c, state)
            runs = [json.loads(x[0]) for x in c.execute("SELECT body FROM daily_probe_cycles")]
            active = [r for r in runs if r["status"] not in TERMINAL]
            if len(active) > 1:
                raise Blocked("multiple_active_cycles_reconcile_required")
            run = active[0] if active else None
            if not run:
                if now >= utc(self.cfg["window"]["valid_until"]):
                    return {"status": "WINDOW_EXPIRED_NO_ENTRY", "order_sent": False}
                if not state["enabled"]:
                    return {"status": self.cfg["mode"] + "_DISABLED", "order_sent": False}
                if self.cfg["mode"] == "LIVE" and self.execution_path != "FREQTRADE_NATIVE":
                    return {"status": "LIVE_account_writer_binding_NOT_ESTABLISHED", "order_sent": False}
                slot = utc(state["next_slot"])
                if now < slot:
                    return {"status": "WAIT_NEXT_SLOT", "next_slot": stamp(slot), "order_sent": False}
                if slot < utc(self.cfg["window"]["valid_from"]) or now >= utc(self.cfg["window"]["valid_until"]):
                    state.update(enabled=False, next_slot=None)
                    self.save(c, state)
                    return {"status": "WINDOW_EXPIRED_NO_ENTRY", "order_sent": False}
                key = self.cfg["mode"] + ":" + self.cfg["account_id"] + ":" + business_day(slot) + ":1"
                run = {"cycle": key, "slot": stamp(slot), "status": "PLANNED", "attempts": 0,
                       "entry_id": "qf-dp-" + hashlib.sha256(key.encode()).hexdigest()[:24],
                       "exit_id": "qf-dx-" + hashlib.sha256(key.encode()).hexdigest()[:24]}
                if any(r["cycle"] == key for r in runs):
                    raise Blocked("cycle_already_recorded")
                self.save_cycle(c, run)
            # Expired planned slots remain red; next day is scheduled without
            # opening any missed day. Existing positions are managed below.
            if run["status"] in ("PLANNED", "RETRY") and now >= utc(run["slot"]) + timedelta(seconds=self.cfg["entry_window_s"]):
                if getattr(writer,'requires_account_permit',False):writer.abort_account(c,run,'SLOT_EXPIRED_BEFORE_DISPATCH')
                run.update(status="MISSED", reason="entry_slot_expired", missed_until=stamp(now))
                self.save_cycle(c, run)
                state["next_slot"] = stamp(next_slot(now, self.cfg["slot_jst"])) if state["enabled"] else None
                self.save(c, state)
                return run
            if run.get("retry_at") and now < utc(run["retry_at"]):
                return run
            if run["status"] in ("PLANNED", "RETRY") and not state["enabled"]:
                if getattr(writer,'requires_account_permit',False):writer.abort_account(c,run,'DISABLED_BEFORE_DISPATCH')
                run.update(status="SKIPPED", reason="owner_disabled_before_entry")
                self.save_cycle(c, run)
                return run
            try:
                snapshot = self._snapshot(writer.observe(pair=run.get("pair", "AUTO"), client_ids=[run["entry_id"], run["exit_id"]]), now)
            except Incompatible as error:
                if run["status"] in ("PLANNED", "RETRY"):
                    run.update(status="SKIPPED", reason=str(error), diagnostic_cycles=0)
                    state["next_slot"] = stamp(next_slot(now, self.cfg["slot_jst"])) if state["enabled"] else None
                    self.save_cycle(c, run)
                    self.save(c, state)
                    return run
                return {**run, "observation": "UNKNOWN", "new_entries_allowed": False}
            except Exception:
                # A failed observation never permits order mutation or clearing
                # a reservation. Native service keeps its existing exit loop.
                return {**run, "observation": "UNKNOWN", "new_entries_allowed": False}
            if run.get("pair") and snapshot["pair"] != run["pair"]:
                return {**run, "observation": "PAIR_BINDING_UNKNOWN_NO_MUTATION"}
            run.setdefault("pair", snapshot["pair"])
            pair = run["pair"]
            orders = snapshot["orders"]
            amount = dec(snapshot["position_amount"])
            pending = snapshot["pending_entry"] is True
            if run["status"] not in ("PLANNED", "RETRY"):
                entry = orders.get(run["entry_id"])
                exit_order = orders.get(run["exit_id"])
                if entry is None:
                    return {**run, "status": "UNKNOWN_ENTRY_NO_RESUBMIT"}
                if amount != 0 and snapshot.get("position_entry_client_id") != run["entry_id"]:
                    return {**run, "status": "POSITION_BINDING_UNKNOWN_NO_MUTATION"}
                if exit_order is not None and exit_order["status"] == "FILLED" and amount == 0 and not pending and snapshot["reconciled"]:
                    run.update(status="COMPLETE", completed_at=stamp(now), entry_order_id=entry["order_id"],
                               exit_order_id=exit_order["order_id"], native_run_id=snapshot["run_id"],
                               cost_receipt=snapshot.get("cost_receipt", "UNKNOWN"))
                    c.execute("DELETE FROM executor_reservations WHERE cycle=?", (run["cycle"],))
                    state["next_slot"] = stamp(next_slot(now, self.cfg["slot_jst"])) if state["enabled"] else None
                elif entry["status"] in SETTLED and amount == 0 and not pending and not run.get("exit_dispatched") and snapshot["reconciled"]:
                    run.update(status="REJECTED", reason="entry_settled_without_position")
                    c.execute("DELETE FROM executor_reservations WHERE cycle=?", (run["cycle"],))
                    state["next_slot"] = stamp(next_slot(now, self.cfg["slot_jst"])) if state["enabled"] else None
                elif now >= utc(run["exit_due"]) or not state["enabled"] or now >= utc(self.cfg["window"]["valid_until"]) or snapshot.get("kill_switch"):
                    if pending:
                        if not run.get("cancel_dispatched"):
                            run["cancel_dispatched"] = True
                            dispatch = ("cancel", {"client_id": run["entry_id"], "pair": pair})
                        run["status"] = "CANCEL_PENDING_RECONCILIATION"
                    elif amount != 0 and not run.get("exit_dispatched"):
                        run["exit_dispatched"] = True
                        run["status"] = "EXIT_INTENT"
                        dispatch = ("exit", {"client_id": run["exit_id"], "pair": pair,
                                              "amount": str(abs(amount)), "reduce_only": True})
                    elif run.get("exit_dispatched"):
                        run["status"] = ("EXIT_UNKNOWN_NO_RESUBMIT" if exit_order is None else
                            "EXIT_TERMINAL_RECONCILIATION_REQUIRED" if exit_order["status"] in SETTLED else "EXIT_PENDING")
                self.save_cycle(c, run)
                self.save(c, state)
            else:
                # Retriable preflight faults are bounded; this does not retry
                # unknown order POSTs. Risk rejection is never a transient fault.
                if snapshot.get("transient_preflight_fault"):
                    run["attempts"] += 1
                    run.update(status="SKIPPED" if run["attempts"] >= 3 else "RETRY",
                               retry_at=stamp(now + timedelta(seconds=2 ** run["attempts"])),
                               reason="transient_preflight_exhausted" if run["attempts"] >= 3 else "transient_preflight")
                    if run["status"] == "SKIPPED":
                        state["next_slot"] = stamp(next_slot(now, self.cfg["slot_jst"]))
                    self.save_cycle(c, run)
                    self.save(c, state)
                    return run
                try:
                    if not snapshot["market_ready"] or not snapshot["reconciled"] or pending or amount != 0 or snapshot.get("kill_switch"):
                        raise Blocked("market_position_pending_reconciliation_or_kill_switch")
                    risk_day = now.date().isoformat()
                    if snapshot["risk_day_utc"] != risk_day:
                        raise Blocked("current_frozen_risk_basis_required")
                    equity, day, peak = map(dec, (snapshot["equity"], snapshot["day_start_equity"], snapshot["peak_equity"]))
                    if day <= 0 or peak <= 0 or equity <= 0:
                        raise Blocked("invalid_equity_basis")
                    state["day_halt"] = False if is_dynamic(self.cfg) else (state["day_halt"] and state["risk_day"] == risk_day) or equity <= day * D("0.95")
                    state["drawdown_halt"] = state["drawdown_halt"] or equity <= peak * (1-dec(self.cfg.get("account_policy",LEGACY_POLICY)["drawdown_fraction"]))
                    state["risk_day"] = risk_day
                    if state["day_halt"] or state["drawdown_halt"]:
                        raise Blocked("risk_new_entries_halted")
                    if not 0 <= (now - utc(snapshot["quote_at"])).total_seconds() <= 15:
                        raise Blocked("stale_market")
                    request = (writer.minimum_order(snapshot) if self.execution_path == "FREQTRADE_NATIVE" else
                               minimum_order(snapshot["ask"], snapshot["filters"], self.cfg["capital_usdt"],
                                             self.cfg["leverage"], snapshot["available_usdt"]))
                    if getattr(writer,'requires_account_permit',False):
                        if not writer.prepare_account(c,run,request,snapshot):
                            run.update(reason='WAIT_ROOT_ACCOUNT_PERMIT')
                            run.setdefault('account_wait_started_at',stamp(now))
                            self.save_cycle(c,run);self.save(c,state)
                            return run
                    self._reserve(c, run, request, snapshot)
                    run.update(status="ENTRY_INTENT", entry_dispatched=True, request=request,
                               exit_due=stamp(now + timedelta(seconds=self.cfg["max_hold_s"])),
                               native_run_id=snapshot["run_id"], config_sha256=self.fingerprint)
                    dispatch = ("enter", {"client_id": run["entry_id"], "pair": pair,
                                          "amount": request["amount"], "max_notional": request["notional"],
                                          "leverage": request.get("leverage",self.cfg["leverage"]), "direction": self.cfg["direction"]})
                except Blocked as e:
                    if getattr(writer,'requires_account_permit',False):writer.abort_account(c,run,'PREDISPATCH_REJECTED:'+str(e))
                    run.update(status="SKIPPED", reason=str(e))
                    state["next_slot"] = stamp(next_slot(now, self.cfg["slot_jst"]))
                self.save_cycle(c, run)
                self.save(c, state)
            # Commit before mutation while retaining the account flock. This
            # linearizes disable against dispatch; disable cannot return and
            # then have this controller dispatch an earlier entry intent.
            # NativeWriter is the in-process sole writer and must not acquire
            # this same flock recursively; all economic routes use its gate.
            if dispatch:
                c.commit()
                action, params = dispatch
                try:
                    getattr(writer, {"enter": "enter_once", "cancel": "cancel_once", "exit": "exit_once"}[action])(**params)
                except Exception:
                    return {**run, "native_request_result": "UNKNOWN_QUERY_SAME_ID_ONLY"}
        return run


def protected_json(path):
    p = Path(path).absolute()
    st = p.lstat()
    if (p.resolve() != p or not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid()
            or st.st_mode & 0o077 or st.st_size > 16_384):
        raise Blocked("protected_owner_file_required")
    return json.loads(p.read_bytes())
