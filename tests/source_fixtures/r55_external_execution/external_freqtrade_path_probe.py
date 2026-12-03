#!/usr/bin/env python3
"""Execute unmodified AST methods extracted from official Freqtrade 2026.11.

Scope: callback routing, not exchange behavior or application integration.
The boundary fakes supply valid sizing and known cancellation status; a sentinel
stops exactly at create_order before any exchange request or DB persistence.
"""
import __future__
import ast
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace


SOURCE = Path(__file__).parent / "external_sources/freqtradebot_2026_11.py"
EXPECTED_BLOB = "1087e90854d4b3233e05f23c9b80098538626b57"
COMMIT = "5defb92b6064de80c19c197f7d7668015118f4ba"


class OrderAttempt(RuntimeError):
    pass


class DependencyException(Exception):
    pass


def load_official_methods():
    raw = SOURCE.read_bytes()
    actual = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
    assert actual == EXPECTED_BLOB, (actual, EXPECTED_BLOB)
    tree = ast.parse(raw, filename=str(SOURCE))
    bot = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "FreqtradeBot")
    names = ("execute_entry", "handle_replace_order")
    methods = [n for n in bot.body if isinstance(n, ast.FunctionDef) and n.name in names]
    assert set(n.name for n in methods) == set(names)
    env = {
        "logger": SimpleNamespace(info=lambda *a, **k: None, warning=lambda *a, **k: None),
        # This fixture's callback returns False without raising; no fallback path is exercised.
        "strategy_safe_wrapper": lambda callback, **kwargs: callback,
        "datetime": datetime, "UTC": timezone.utc, "DependencyException": DependencyException,
    }
    compiled = compile(ast.Module(body=methods, type_ignores=[]), str(SOURCE), "exec",
                       flags=__future__.annotations.compiler_flag)
    exec(compiled, env)
    return {n.name: env[n.name] for n in methods}, {
        "commit": COMMIT, "git_blob": actual, "sha256": hashlib.sha256(raw).hexdigest(),
        "source_url": f"https://github.com/freqtrade/freqtrade/blob/{COMMIT}/freqtrade/freqtradebot.py",
        "methods": [{"name": n.name, "start_line": n.lineno, "end_line": n.end_lineno} for n in methods],
    }


class Harness:
    def __init__(self, cancel_confirmed=True):
        self.confirm_calls = 0
        self.order_attempts = []
        self.cancel_calls = 0
        self.cancel_confirmed = cancel_confirmed
        self.replace_failed = []
        self.strategy = SimpleNamespace(
            order_time_in_force={"entry": "GTC"}, order_types={"entry": "limit"},
            confirm_trade_entry=self.reject_entry,
        )
        self.exchange = SimpleNamespace(create_order=self.record_attempt)

    def reject_entry(self, **kwargs):
        self.confirm_calls += 1
        return False

    def get_valid_enter_price_and_stake(self, pair, price, stake, *args):
        return price or 100.0, stake, 1.0

    def handle_similar_open_order(self, *args):
        return False

    def handle_cancel_order(self, *args, **kwargs):
        self.cancel_calls += 1
        return self.cancel_confirmed

    def replace_order_failed(self, trade, msg):
        self.replace_failed.append(msg)

    def record_attempt(self, **kwargs):
        self.order_attempts.append(kwargs)
        raise OrderAttempt("Stopped at exchange create_order boundary; nothing transmitted")


def run():
    methods, provenance = load_official_methods()
    for name, method in methods.items():
        setattr(Harness, name, method)

    initial = Harness()
    initial_result = initial.execute_entry("BTC/USDT:USDT", 100.0, price=100.0)
    assert initial_result is False and initial.confirm_calls == 1 and not initial.order_attempts

    trade = SimpleNamespace(pair="BTC/USDT:USDT", leverage=1.0, is_short=False)
    order_obj = SimpleNamespace(safe_remaining=1.0, safe_price=100.0)
    replace = Harness()
    try:
        replace.handle_replace_order({"status": "open"}, order_obj, trade, 99.0, True,
                                     "fixture_reprice", replacing=True)
    except OrderAttempt:
        pass
    assert replace.cancel_calls == 1 and replace.confirm_calls == 0
    assert len(replace.order_attempts) == 1 and replace.order_attempts[0]["reduceOnly"] is False

    cancel_unknown = Harness(cancel_confirmed=False)
    cancel_unknown.handle_replace_order({"status": "open"}, order_obj, trade, 99.0, True,
                                        "fixture_reprice", replacing=True)
    assert cancel_unknown.cancel_calls == 1 and not cancel_unknown.order_attempts

    jst = timezone(timedelta(hours=9))
    expiry = datetime(2026, 12, 9, 20, 7, tzinfo=jst)
    observed = datetime(2026, 12, 3, 15, 47, tzinfo=jst)  # root's frozen observation time
    weekly_weekday = 3  # Thursday
    last_slot = (expiry - timedelta(days=(expiry.weekday() - weekly_weekday) % 7)).replace(
        hour=9, minute=0, second=0, microsecond=0
    )
    if last_slot > expiry:
        last_slot -= timedelta(days=7)
    next_slot = last_slot + timedelta(days=7)
    assert last_slot < observed < expiry < next_slot
    result = {
        "status": "PASS", "environment": "OFFLINE_OFFICIAL_METHODS_WITH_BOUNDARY_FAKES",
        "provenance": provenance,
        "callback_path": {
            "initial": {"confirm_return": False, "confirm_calls": initial.confirm_calls,
                        "order_attempts": len(initial.order_attempts)},
            "replace_after_confirmed_cancel": {
                "confirm_would_return": False, "confirm_calls": replace.confirm_calls,
                "order_attempts": len(replace.order_attempts),
                "at_create_order": replace.order_attempts[0],
            },
            "replace_after_unconfirmed_cancel": {"order_attempts": len(cancel_unknown.order_attempts)},
        },
        "scheduling_counterexample": {
            "premise": "supplied_Thursday_0900_schedule; not_assertion_about_actual_exit_channels",
            "source_comments": [
                "https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7369205199",
                "https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7363467096",
            ],
            "observation_example_jst": observed.isoformat(), "expiry_jst": expiry.isoformat(),
            "last_weekly_slot_before_expiry_jst": last_slot.isoformat(),
            "next_weekly_slot_jst": next_slot.isoformat(),
            "last_slot_already_past_hours": str((observed-last_slot).total_seconds()/3600),
            "decision": "cannot_now_retroactively_schedule_exit_at_last_slot; inspect_actual_exit_contract",
        },
        "limits": [
            "No exchange or database IO", "Not a full Freqtrade installation test",
            "Sizing and cancellation success/failure are explicit fixtures",
            "No assertion that the deployed strategy lacks independent exit or stoploss logic",
        ],
    }
    return result


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
