#!/usr/bin/env python3
"""Replay the frozen selector's early branches without importing production code.

Only unchanged AST function definitions from the hash-pinned source are
executed. Production imports are inert test doubles. This proves control
flow on synthetic states, not deployment, SDK compatibility, qualification,
exchange state, or order outcomes.
"""
import argparse
import ast
import hashlib
import json
import re
import sys
import tempfile
import types
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

EXPECTED_COMMIT = "b603b7bd79ad27c782199856fa50341de6b62607"
SOURCE_PATH = "executor/native_test_rotation.py"
EXPECTED_GIT_BLOB = "1de3dd5a9bc8b69f07dd3d4b5f17f66e55a29555"
EXPECTED_SHA256 = "0a1a9607c7e48cc4b82a5906747ac54a34a6ca70573e398a1871bd679b3bd0e3"
EXPECTED_BYTES = 52004


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--main-root", required=True, type=Path,
                        help="Checkout of the pinned main commit; source bytes are verified.")
    parser.add_argument("--output", type=Path,
                        help="Optional JSON output file; stdout always receives the same JSON.")
    args = parser.parse_args()
    source = args.main_root.resolve() / SOURCE_PATH
    raw = source.read_bytes()
    actual_git_blob = hashlib.sha1(
        b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()
    actual_sha256 = hashlib.sha256(raw).hexdigest()
    if (actual_git_blob, actual_sha256, len(raw)) != (
            EXPECTED_GIT_BLOB, EXPECTED_SHA256, EXPECTED_BYTES):
        parser.error("Pinned selector source differs: do not reuse this result on changed source.")

    tree = ast.parse(raw, filename=SOURCE_PATH)
    names = {"need", "timestamp", "due", "_consider_held_test", "consider", "rank_evidence"}
    nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names]
    assert {n.name for n in nodes} == names

    class ContractError(ValueError):
        pass

    scope = dict(datetime=datetime, timedelta=timedelta, timezone=timezone,
                 Decimal=Decimal, Path=Path, json=json, re=re, ContractError=ContractError)
    exec(compile(ast.Module(body=nodes, type_ignores=[]), SOURCE_PATH, "exec"), scope)

    def forbidden(*a, **kw):
        raise AssertionError("The synthetic replay crossed its intended early branch")

    native = types.ModuleType("executor.freqtrade_native_supervisor")
    native._read = lambda path, **kw: Path(path).read_bytes()
    consumer = types.ModuleType("executor.freqtrade_consumer")
    consumer._json = lambda value: json.dumps(value).encode()
    supervisor_mod = types.ModuleType("executor.freqtrade_supervisor")
    for key in ("collect_native", "risk_control", "public_quotes", "_atomic"):
        setattr(supervisor_mod, key, forbidden)
    account = types.ModuleType("executor.account_native_root")
    account.NativeAccountRoot = forbidden
    executor = types.ModuleType("executor")
    executor.__path__ = []
    executor.freqtrade_native_supervisor = native
    for name, module in {
        "executor": executor,
        "executor.freqtrade_native_supervisor": native,
        "executor.freqtrade_consumer": consumer,
        "executor.freqtrade_supervisor": supervisor_mod,
        "executor.account_native_root": account,
    }.items():
        sys.modules[name] = module
    calls = {"candidate": 0}

    def candidate(*a, **kw):
        calls["candidate"] += 1
        raise AssertionError("The replay unexpectedly scanned a new candidate")

    scope["_candidate"] = candidate
    now = datetime(2026, 12, 3, 7, 32, tzinfo=timezone.utc)
    outputs = []
    with tempfile.TemporaryDirectory(prefix="qf-candidate-selector-") as folder:
        root = Path(folder)
        digest = "synthetic-current-package"
        run_id = "synthetic-current-run"
        anchor = root / digest / "control/native_rotation_clock.json"
        anchor.parent.mkdir(parents=True)
        anchor.write_text(json.dumps(dict(
            run_id=run_id, started_at="2026-12-03T00:00:00Z")), encoding="utf-8")
        obj = SimpleNamespace(consumer=SimpleNamespace(directory=root))
        record = dict(package_sha256=digest, run_id=run_id, mode="LIVE",
                      account_execution_role="ORIGINAL_STRATEGY",
                      pairs=[f"SYNTH{i}/USDT:USDT" for i in range(30)],
                      expires_at="2026-12-09T11:07:00Z")
        for label, clock, completed in [
            ("three_held_before_expiry", now, 0),
            ("three_held_after_expiry_and_three_closes", now + timedelta(days=8), 3),
        ]:
            snapshot = dict(trades=[{"is_open": True} for _ in range(3)],
                            orders=[], completed_rounds=completed)
            observed = dict(control={"reconciliation": "PASS"}, native_snapshot=snapshot)
            result = scope["consider"](obj, record, observed, now=clock)
            assert result is None and calls["candidate"] == 0
            outputs.append(dict(case=label, due=scope["due"](
                snapshot, "2026-12-03T00:00:00Z", clock, record["expires_at"]),
                result=result, candidate_calls=calls["candidate"]))

        # Newly qualified packages are not consulted before an incumbent's
        # rotation trigger. This incumbent is already a 30-pair package.
        flat = dict(trades=[], orders=[], completed_rounds=0)
        result = scope["consider"](obj, record,
            dict(control={"reconciliation": "PASS"}, native_snapshot=flat), now=now)
        assert result is None and calls["candidate"] == 0
        outputs.append(dict(case="flat_30_pairs_before_due", result=result,
                            candidate_calls=calls["candidate"]))

    # A newer publication can rank below an older package on original evidence.
    # This is synthetic ranking, not a reconstruction of the three real packages.
    synthetic_evidence = [
        ("newer_low_rank", {"double_cost": {"profit_total_abs": "79.57"},
                            "walk_forward": []}),
        ("older_higher_rank", {"double_cost": {"profit_total_abs": "63.29"},
                              "walk_forward": [{"metrics": {"profit_total_abs": "1"}}]}),
    ]
    ranked = sorted(((scope["rank_evidence"](e), name)
                     for name, e in synthetic_evidence), reverse=True)
    outputs.append(dict(case="rank_before_publication_time",
                        ranking=[name for _, name in ranked]))
    out = dict(source_commit=EXPECTED_COMMIT, source_path=SOURCE_PATH,
               source_git_blob=actual_git_blob, source_sha256=actual_sha256,
               source_bytes=len(raw),
               method="Unmodified AST functions; inert imports; synthetic state; no network, no orders",
               scope="Control-flow probe only; not SDK, production, or economic qualification evidence",
               result="PASS", cases=outputs)
    rendered = json.dumps(out, indent=2, ensure_ascii=False) + "\n"
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    print(rendered, end="")


if __name__ == "__main__":
    main()
