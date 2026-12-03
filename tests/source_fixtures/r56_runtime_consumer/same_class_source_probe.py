#!/usr/bin/env python3
"""Same class name does not replace the current LIVE source/feedback contract.

Run exact main methods, pinned by Git blob, on explicit synthetic identities and
temporary SQLite records. This is not a signed-package or production run.
"""
import argparse
import ast
from contextlib import closing
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import json
from pathlib import Path
import re
import sqlite3
from tempfile import TemporaryDirectory
from types import MethodType, SimpleNamespace

from run_probe import BASELINE, DEFAULT_ROOT, load_methods, pinned


class Blocked(ValueError):
    pass


class GateError(ValueError):
    pass


def run(main_root):
    if not __debug__:
        raise RuntimeError("assertions_required_run_without_optimization")
    provenance = {}
    root = Path(main_root)
    position = root / "executor/position_policy.py"
    policy_raw = pinned(position, "e1cb2a1870ab6bd61fec84f600f55180ee60b1b5")
    policy_tree = ast.parse(policy_raw)
    legacy = next(n.value for n in policy_tree.body if isinstance(n, ast.Assign)
                  and any(isinstance(t, ast.Name) and t.id == "LEGACY_POLICY" for t in n.targets))
    legacy = ast.literal_eval(legacy)
    policy_env = {}
    policy_functions, provenance["position_policy"] = load_methods(position,
        "e1cb2a1870ab6bd61fec84f600f55180ee60b1b5", ["is_dynamic"], policy_env)

    worker_env = dict(datetime=datetime, timedelta=timedelta, timezone=timezone,
        Decimal=Decimal, D=Decimal, json=json, re=re, hashlib=hashlib,
        Blocked=Blocked, LEGACY_POLICY=legacy, is_dynamic=policy_functions["is_dynamic"], MAX_MESSAGE_BYTES=16384)
    _, provenance["worker_helpers"] = load_methods(root / "executor/daily_probe_ctl.py",
        "4977d6dda8031e84d4496bd71f07bb7cbeee5ddb", ["dec", "utc", "stamp", "encoded"], worker_env)
    _, provenance["worker_shared_helpers"] = load_methods(root / "executor/account_native_client.py",
        "c1a980b1e9ab15881690b50388a48638ef914bb9", ["need", "h", "_without_signal_context"], worker_env)
    worker_methods, provenance["worker"] = load_methods(root / "executor/account_native_client.py",
        "c1a980b1e9ab15881690b50388a48638ef914bb9", ["row", "expected", "predispatch"], worker_env, cls="WorkerPermit")

    gate_env = dict(datetime=datetime, timedelta=timedelta, timezone=timezone, Decimal=Decimal,
        InvalidOperation=InvalidOperation, GateError=GateError, json=json, re=re, hashlib=hashlib, sqlite3=sqlite3)
    _, provenance["gate_helpers"] = load_methods(root / "executor/account_gate_v1.py",
        "8cbd3b3fb8cae574f66fb3fa3c5ca469eee7fb74", ["need", "number", "utc", "encoded", "digest", "stamp", "ident", "sha"], gate_env)
    gate_methods, provenance["gate"] = load_methods(root / "executor/account_gate_v1.py",
        "8cbd3b3fb8cae574f66fb3fa3c5ca469eee7fb74", ["_state", "_entry_reason", "reserve_intent"], gate_env, cls="AccountGate")

    contract_source = root / "producer/contract_v1.py"
    contract_raw = pinned(contract_source, "c1009887f741ed4d14d51fffb59137952e2da50b")
    contract_env = {}
    exec(compile(contract_raw, str(contract_source), "exec"), contract_env)
    provenance["contract"] = {"path": str(contract_source), "git_blob": "c1009887f741ed4d14d51fffb59137952e2da50b"}
    feedback_env = dict(json=json, ContractError=contract_env["ContractError"],
        canonical=contract_env["canonical"], sha256=contract_env["sha256"], utc=contract_env["utc"],
        MAX_SOURCE_DOCUMENT=4100000)
    feedback_functions, provenance["feedback"] = load_methods(root / "executor/feedback_v1.py",
        "37bfef2469805f03dddebfda2d111f9895b8f4ab", ["need", "native_bytes", "native_document", "entry_request_evidence"], feedback_env)

    now = datetime(2026, 12, 3, 8, 0, 0, tzinfo=timezone.utc)
    stamp = worker_env["stamp"]
    encoded = worker_env["encoded"]
    klass = "QFFixedDataStrategy"
    pair = "BTC/USDT:USDT"
    record_a = dict(mode="LIVE", run_id="live-writer-A", package_sha256="a" * 64,
        strategy_class=klass, strategy_sha256="c" * 64, params_sha256="d" * 64,
        pairs=[pair], expires_at=stamp(now + timedelta(days=1)))
    record_b = dict(record_a, run_id="live-source-B", package_sha256="b" * 64, params_sha256="e" * 64)
    assert record_a["strategy_class"] == record_b["strategy_class"]
    assert record_a["strategy_sha256"] == record_b["strategy_sha256"]
    assert record_a["params_sha256"] != record_b["params_sha256"]
    choice = dict(entry_authority_version=1, writer_run_id=record_a["run_id"], run_id=record_b["run_id"],
        package_sha256=record_b["package_sha256"], prepared_sha256=gate_env["digest"](record_b),
        selected_at=stamp(now), expires_at=record_b["expires_at"])
    worker = SimpleNamespace(binding=record_a, cfg={"source_commit": BASELINE, "signal_ttl_seconds": 60},
        environment="LIVE", clock=lambda: now)
    for name, method in worker_methods.items():
        setattr(worker, name, MethodType(method, worker))
    request_a = worker.expected("qf-same-class-A", stamp(now), pair)
    worker_b = SimpleNamespace(binding=record_b, cfg=worker.cfg, environment="LIVE", clock=lambda: now)
    worker_b.expected = MethodType(worker_methods["expected"], worker_b)
    request_b = worker_b.expected("qf-same-class-A", stamp(now), pair)
    assert request_a["strategy_id"] == request_b["strategy_id"] == klass
    assert request_a["package_sha256"] == record_a["package_sha256"]
    assert request_b["package_sha256"] == record_b["package_sha256"]

    gate = SimpleNamespace(mode="LIVE", incident=None, scope="fixture-live-account", clock=lambda: now,
        dynamic=False, policy=legacy, caps={k: Decimal(v) for k, v in legacy.items() if k in
            {"max_order_notional", "max_leverage", "max_total_margin"}}, commission_quote_check=None)
    for name, method in gate_methods.items():
        setattr(gate, name, MethodType(method, gate))
    state = {"live_enabled": True, "day_halt": False, "drawdown_halt": False,
        "observation": {"observed_at": stamp(now), "execution_version": BASELINE, "reconciled": True,
            "unknown_orders": 0, "pair_notionals": {}, "position_margin": "0", "equity": "500"}}
    body_a = {**request_a, "expires_at": stamp(now + timedelta(seconds=60))}
    body_b = {**request_b, "expires_at": stamp(now + timedelta(seconds=60))}

    with TemporaryDirectory(prefix="r56-same-class-") as tmp:
        db = Path(tmp) / "existing-consumer.sqlite3"
        with closing(sqlite3.connect(db)) as c, c:
            c.execute("CREATE TABLE runs (digest TEXT PRIMARY KEY,run_id TEXT,status TEXT,record TEXT)")
            c.execute("CREATE TABLE account_gate_scope (scope TEXT PRIMARY KEY,body TEXT)")
            c.execute("CREATE TABLE account_gate_intents (scope TEXT,body TEXT,state TEXT,receipt TEXT)")
            c.execute("CREATE TABLE account_native_requests (client_id TEXT PRIMARY KEY,body TEXT,phase TEXT,order_id TEXT,reason TEXT)")
            c.execute("INSERT INTO runs VALUES (?,?,?,?)", (record_a["package_sha256"],record_a["run_id"],"RUNNING",encoded(record_a)))
            c.execute("INSERT INTO runs VALUES (?,?,?,?)", (record_b["package_sha256"],record_b["run_id"],"PREPARED",encoded(record_b)))
            c.execute("INSERT INTO account_gate_scope VALUES (?,?)", (gate.scope,encoded(state)))
        with closing(sqlite3.connect(db)) as c:
            old_reason = gate._entry_reason(c, body_a, Decimal("50"), Decimal("1"))
            assert old_reason is None
            new_direct_reason = gate._entry_reason(c, body_b, Decimal("50"), Decimal("1"))
            assert new_direct_reason == "RUN_NOT_CURRENT_AUTHORITATIVE"
            state["entry_source"] = choice
            c.execute("UPDATE account_gate_scope SET body=? WHERE scope=?", (encoded(state),gate.scope));c.commit()
            source_body = {**body_a, "entry_source": choice}
            source_reason = gate._entry_reason(c, source_body, Decimal("50"), Decimal("1"))
            assert source_reason == "ENTRY_SOURCE_NOT_SELECTED"
            try:
                gate.reserve_intent({**request_a, "entry_source": choice})
            except GateError as error:
                reserve_reason = str(error)
            else:
                raise AssertionError("Existing LIVE entry_source must not become authorized by class equality")
            assert reserve_reason == "TEST_entry_source_only"
            try:
                worker.predispatch(c, client_id="qf-same-class-A", slot=stamp(now), pair=pair, entry_source=choice)
            except Blocked as error:
                worker_reason = str(error)
            else:
                raise AssertionError("Existing LIVE worker source check unexpectedly passed")
            assert worker_reason == "account_entry_source_signal_window"
            request_count = c.execute("SELECT COUNT(*) FROM account_native_requests").fetchone()[0]
            assert request_count == 0

    event = dict(pair=pair, run_id=record_a["run_id"], package_sha256=record_a["package_sha256"], entry_order_ids=["12345"])
    def evidence(body):
        raw = encoded(body)
        item = dict(pair=pair, order_id="12345", client_id="qf-same-class-A", body=raw,
            body_sha256=hashlib.sha256(raw.encode()).hexdigest())
        return feedback_functions["entry_request_evidence"](record_a, {"entry_request_originals": [item]}, event)
    old_evidence, rebound_evidence = evidence(request_a), evidence(request_b)
    assert old_evidence["status"] == "AVAILABLE" and len(old_evidence["requests"]) == 1
    assert rebound_evidence["status"] == "UNKNOWN" and not rebound_evidence["requests"]

    return {"status": "PASS", "baseline": BASELINE, "environment": "OFFLINE_EXACT_MAIN_METHODS_REAL_SQLITE_SYNTHETIC_IDENTITIES",
        "same_class": klass, "same_strategy_source": True, "different_parameters_and_packages": True,
        "provenance": provenance,
        "gate": {"original_running_A": "PASS" if old_reason is None else old_reason,
            "prepared_B_as_writer": new_direct_reason, "A_with_selected_B_source": source_reason,
            "reserve_A_with_B_source": reserve_reason},
        "worker": {"expected_identity_still_A": True, "predispatch_with_B_source": worker_reason,
            "requests_written": request_count},
        "feedback": {"original_A_body": old_evidence["status"], "same_class_B_body_on_original_A_event": rebound_evidence["status"]},
        "limits": ["No package signatures or production admission tested", "Synthetic A/B records and isolated account observation",
            "No deployment, network, orders or key access", "Same class + new signed data remains a valid proposed architecture requiring consumer changes"]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--main-root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = run(args.main_root.resolve())
    rendered = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.write_text(rendered)
        print(json.dumps({"status": result["status"], "result": str(args.output.resolve())}))
    else:
        print(rendered, end="")
