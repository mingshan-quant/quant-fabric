#!/usr/bin/env python3
"""Reproduce the frozen three-arm adapter experiment from an ordinary checkout.

python tools/benchmark_expression_panel_cache.py --output /tmp/qf-panel-cache
Only numpy/pandas are needed. IStrategy is a constructor stub, explicitly not a
full SDK result. A is read by git show at BASELINE; no checkout is modified.
Use --c-adapter to retain an earlier frozen C while revising B.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict
import gzip
import hashlib
import importlib.util
import json
from pathlib import Path
import pickle
import resource
import subprocess
import sys
import time
from types import ModuleType, SimpleNamespace

import numpy as np
import pandas as pd

BASELINE = "114b09d12535c75b670a3bd9040f06b39a22ec33"
PINS = {
    "producer/expression_panel_strategy.py": "0a8e152dbf3ede1af02f519026cbdc04276bcf1b",
    "tools/expression_panel.py": "e22f1dcbe67b21b9369b40743c51ace33c73b0f9",
    "tools/alpha_factory.py": "f7b5282f2d44d3e37b25173dedea701d178d9f65",
    "tools/vec_panel_screen.py": "1ff370fb97b4bc137cc091e9cdf829a35ed7e5c2",
    "tools/panel_from_pit.py": "60e40abc8722ba70f8e7af5dd886378cb78d714e",
}
EXPRESSIONS = ("ret_24h", "trade_size", "trades", "taker_imb",
               "rank_mul(ret_24h,trade_size)", "delta(trades,6)")
HOUR = 3_600_000


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode()


def corpus():
    """Exactly the pre-generation INPUT_FREEZE.json recipe; no input tuning."""
    rng = np.random.default_rng(20261203)
    dates = pd.date_range("2026-10-01T00:00:00Z", periods=337, freq="h")
    frames = {}
    for j in range(30):
        returns = rng.normal(.00015 + .00001 * j, .009, 337)
        close = (20 + j) * np.exp(np.cumsum(returns))
        opn = np.r_[close[0], close[:-1]]
        spread = rng.uniform(.001, .01, 337)
        volume = rng.lognormal(8 + .01 * j, .4, 337)
        quote = volume * close * rng.uniform(.98, 1.02, 337)
        count = rng.integers(300, 2000, 337)
        taker = quote * rng.uniform(.2, .8, 337)
        frames[f"COIN{j:02d}/USDT:USDT"] = pd.DataFrame({
            "date": dates, "open": opn, "high": np.maximum(opn, close) * (1 + spread),
            "low": np.minimum(opn, close) * (1 - spread), "close": close,
            "volume": volume, "quote_volume": quote, "count": count,
            "taker_quote": taker})
    return frames


def exact_frame(frame):
    """Full cells, clocks, index, columns, dtypes; floats keep every bit."""
    def scalar(x):
        if isinstance(x, (float, np.floating)):
            return {"float_hex": float(x).hex()}
        if isinstance(x, pd.Timestamp):
            return {"timestamp": x.isoformat()}
        if isinstance(x, np.generic):
            return x.item()
        return x
    return {"columns": list(frame.columns), "dtypes": [str(t) for t in frame.dtypes],
            "index": [scalar(x) for x in frame.index], "index_name": frame.index.name,
            "data": [[scalar(x) for x in row] for row in frame.itertuples(index=False, name=None)]}


def pin_sources(root):
    out = {}
    for name, expected in PINS.items():
        raw = (root / name).read_bytes()
        blob = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
        if blob != expected:
            raise ValueError("baseline_source_changed:" + name)
        out[name] = {"git_blob": blob, "sha256": sha(raw)}
    return out


def load_core(original):
    sys.path[:0] = [str(original), str(original / "tools")]
    spec = importlib.util.spec_from_file_location("qf_cache_benchmark_core", original / "tools/expression_panel.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def c_adapter(candidate):
    """Experimental C only: complete raw-object serialization, never loads."""
    import ast
    text = (candidate / "producer/expression_panel_strategy.py").read_text()
    tree = ast.parse(text)
    owner = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "QFExpressionPanel")
    method = next(n for n in owner.body if isinstance(n, ast.FunctionDef) and n.name == "_evaluate_panel")
    lines = text.splitlines(keepends=True)
    replacement = '''    def _evaluate_panel(self, peers, clocks, funding):
        if "funding_rate_last" in self.panel_spec.expression:
            self._panel_evaluation_cache = None
            return evaluate_panel(self.panel_spec, peers, clocks, funding=funding)
        raw = pickle.dumps((self.panel_spec, tuple(clocks),
                            tuple((p, peers[p]) for p in self.panel_spec.pairs)), protocol=5)
        key = hashlib.sha256(raw).digest()
        cached = self._panel_evaluation_cache
        if cached is not None and cached[0] == key:
            return cached[1]
        points = evaluate_panel(self.panel_spec, peers, clocks, funding=funding)
        self._panel_evaluation_cache = (key, points)
        return points
'''
    return "".join(lines[:method.lineno - 1] + [replacement] + lines[method.end_lineno:]).replace(
        "from collections.abc import Mapping", "from collections.abc import Mapping\nimport hashlib\nimport pickle")


def bundle_module(core, original, candidate, c_root, arm, expression, frames):
    root = {"A": original, "B": candidate, "C": c_root}[arm]
    core.__file__ = str(root / "tools/expression_panel.py")
    spec = core.PanelSpec(expression=expression, pairs=tuple(frames), rebalance_hours=6,
                          quantile=.2, min_n=30,
                          first_execution_ms=int(frames[next(iter(frames))].date.iloc[24].value // 1_000_000))
    code = core.render_strategy_bundle(original, spec)
    if arm != "C" and len(code.encode()) > 50_000:
        raise AssertionError(("strategy_package_50000_byte_limit", arm, len(code.encode())))
    freqtrade, strategy = ModuleType("freqtrade"), ModuleType("freqtrade.strategy")
    class IStrategy:
        def __init__(self, config):
            self.config = config
    strategy.IStrategy = IStrategy
    sys.modules.update(freqtrade=freqtrade, **{"freqtrade.strategy": strategy})
    name = "qf_cache_arm_" + arm + "_" + sha(expression.encode())[:8]
    module = ModuleType(name)
    sys.modules[name] = module
    exec(compile(code, name + ".py", "exec"), module.__dict__)
    module._bundle_bytes = len(code.encode())
    module._bundle_sha256 = sha(code.encode())
    return module


class Provider:
    def __init__(self, frames):
        self.frames, self.reads, self.closed_calls = frames, 0, 0
        self.bad_closed = False
    def get_pair_dataframe(self, pair, timeframe):
        self.reads += 1
        return self.frames[pair]
    def closed(self, until):
        self.closed_calls += 1
        return {} if self.bad_closed else self.frames


def subject(module, frames):
    config = {"dry_run": True, "timeframe": "1h",
              "exchange": {"pair_whitelist": list(frames)}}
    instance = module.QFExpressionPanel(config)
    instance.dp = Provider(frames)
    if callable(instance.bind_closed_panel):
        instance.bind_closed_panel(instance.dp.closed)
    return instance


def callback(instance, frame, pair):
    metadata = {"pair": pair}
    output = instance.populate_indicators(frame.copy(deep=True), metadata)
    output = instance.populate_entry_trend(output, metadata)
    return instance.populate_exit_trend(output, metadata)


def count_evaluations(module):
    original = module.evaluate_panel
    counter = [0]
    def counted(*args, **kwargs):
        counter[0] += 1
        return original(*args, **kwargs)
    module.evaluate_panel = counted
    return counter


def assert_exact(expected, actual):
    pd.testing.assert_frame_equal(expected, actual, check_exact=True, check_dtype=True)


def verify(core, original, candidate, c_root):
    checks = []
    for expression in EXPRESSIONS:
        for arm in ("B", "C"):
            frames = corpus()
            target, peer = list(frames)[0], list(frames)[-1]
            a = bundle_module(core, original, candidate, c_root, "A", expression, frames)
            b = bundle_module(core, original, candidate, c_root, arm, expression, frames)
            base, cached = subject(a, frames), subject(b, frames)
            calls = count_evaluations(b)
            frozen_target = frames[target].copy(deep=True)
            want = callback(base, frozen_target, target)
            first = callback(cached, frozen_target, target)
            assert_exact(want, first)
            first.loc[:, "panel_score"] = -12345.
            first.loc[:, "enter_long"] = 7
            assert_exact(want, callback(cached, frozen_target, target))
            assert calls[0] == 1, (arm, expression, "output_mutation_hit")
            for column, row, value in (("close", 335, frames[peer].loc[335, "close"] * 1.2),
                                       ("count", 335, int(frames[peer].loc[335, "count"]) + 999),
                                       ("open", 333, np.nextafter(frames[peer].loc[333, "open"], np.inf))):
                before = calls[0]
                frames[peer].loc[row, column] = value
                assert_exact(callback(base, frozen_target, target), callback(cached, frozen_target, target))
                assert calls[0] == before + 1, (arm, expression, "revision", column)
            before = calls[0]
            frames[peer] = frames[peer].drop(index=330)
            assert_exact(callback(base, frozen_target, target), callback(cached, frozen_target, target))
            assert calls[0] == before + 1, (arm, expression, "missing_hour")
            before = calls[0]
            frames[peer] = None
            assert_exact(callback(base, frozen_target, target), callback(cached, frozen_target, target))
            assert calls[0] == before + 1, (arm, expression, "missing_peer")
            frames[peer] = corpus()[peer]
            callback(cached, frozen_target, target)
            before = calls[0]
            assert_exact(callback(base, frozen_target.iloc[:-1], target),
                         callback(cached, frozen_target.iloc[:-1], target))
            assert calls[0] == before + 1, (arm, expression, "complete_clocks")
            settings = cached.config
            settings["exchange"]["pair_whitelist"] = list(reversed(list(frames)))
            try:
                callback(cached, frozen_target, target)
            except ValueError as error:
                assert str(error) == "expression_panel_strategy_spec_changed"
            else:
                raise AssertionError("mutated_pool_reused")
            settings["exchange"]["pair_whitelist"] = list(frames)
            settings["qf_expression_panel"] = {**asdict(cached.panel_spec), "quantile": .3}
            try:
                callback(cached, frozen_target, target)
            except ValueError as error:
                assert str(error) == "expression_panel_strategy_spec_changed"
            else:
                raise AssertionError("mutated_spec_reused")
            del settings["qf_expression_panel"]
            cached.process_only_new_candles = True
            try:
                callback(cached, frozen_target, target)
            except ValueError as error:
                assert str(error) == "expression_panel_strategy_spec_changed"
            else:
                raise AssertionError("sdk_timestamp_cache_enabled")
            cached.process_only_new_candles = False
            if callable(cached.bind_closed_panel):
                callback(cached, frozen_target, target)
                before = cached.dp.closed_calls
                cached.dp.bad_closed = True
                try:
                    callback(cached, frozen_target, target)
                except ValueError as error:
                    assert str(error) == "expression_panel_closed_panel_pool"
                else:
                    raise AssertionError("closed_provider_validation_skipped")
                assert cached.dp.closed_calls == before + 1
            isolated = subject(b, frames)
            before = calls[0]
            callback(isolated, frozen_target, target)
            assert calls[0] == before + 1, "cross_instance_reuse"
            checks.append({"arm": arm, "expression": expression, "status": "PASS"})
    # Funding is deliberately not cached. Its valid and unavailable behavior
    # must remain exactly the original callback's behavior.
    for arm in ("B", "C"):
        frames = corpus()
        pair = next(iter(frames))
        modules = [bundle_module(core, original, candidate, c_root, k, "funding_rate_last", frames)
                   for k in ("A", arm)]
        instances = [subject(m, frames) for m in modules]
        events = {p: {"events": [(int(f.date.iloc[i].value // 1_000_000), .0001, float(f.close.iloc[i]))
                                 for i in range(0, 337, 8)],
                      "known": pd.Series(True, index=pd.DatetimeIndex(f.date))}
                  for p, f in frames.items()}
        for instance in instances:
            instance.dp.get_qf_panel_funding = lambda pair, until_ms: events[pair]
        calls = count_evaluations(modules[1])
        for _ in range(2):
            assert_exact(callback(instances[0], frames[pair], pair), callback(instances[1], frames[pair], pair))
        assert calls[0] == 2, "funding_wrongly_cached"
        old = events[pair]["events"][-1]
        events[pair]["events"][-1] = (old[0], .0007, old[2])
        assert_exact(callback(instances[0], frames[pair], pair), callback(instances[1], frames[pair], pair))
        assert calls[0] == 3
        errors = []
        for instance in instances:
            del instance.dp.get_qf_panel_funding
            try:
                callback(instance, frames[pair], pair)
            except ValueError as error:
                errors.append((type(error).__name__, str(error)))
        assert len(errors) == 2 and errors[0] == errors[1], errors
        checks.append({"arm": arm, "expression": "funding_rate_last", "status": "PASS_original_bypass"})
    return checks


def worker(args):
    original, candidate, output = args.original_root, args.candidate_root, args.output
    core, frames = load_core(original), corpus()
    rows = []
    for i, expression in enumerate(EXPRESSIONS):
        module = bundle_module(core, original, candidate, output / "c_source", args.arm, expression, frames)
        instance, calls = subject(module, frames), count_evaluations(module)
        w0, c0 = time.perf_counter(), time.process_time()
        outputs = [callback(instance, frame, pair) for pair, frame in frames.items()]
        wall, cpu = time.perf_counter() - w0, time.process_time() - c0
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        raw = canonical([exact_frame(frame) for frame in outputs])
        path = output / (args.arm + "_output_" + str(i) + ".json.gz")
        path.write_bytes(gzip.compress(raw, mtime=0))
        row = {"expression": expression, "wall_seconds": wall, "cpu_seconds": cpu,
               "rss_peak_kib": peak, "evaluate_calls": calls[0], "peer_reads": instance.dp.reads,
               "closed_calls": instance.dp.closed_calls, "callback_count": 30,
               "callbacks_per_second": 30 / wall, "rows_per_second": 30 * 337 / wall,
               "output_sha256": sha(raw), "bundle_bytes": module._bundle_bytes,
               "bundle_sha256": module._bundle_sha256}
        rows.append(row)
        print(json.dumps({"arm": args.arm, **row}), flush=True)
    (output / (args.arm + "_result.json")).write_bytes(canonical(rows))


def verify_native_cache_guard(core, original, candidate, c_root):
    class MutableNumber:
        def __init__(self, value):
            self.value = value
        def __float__(self):
            return float(self.value)
        def __deepcopy__(self, memo):
            raise TypeError("numeric_cell_cannot_be_deepcopied")
    class NativeFrameSubclass(pd.DataFrame):
        pass
    class Label(str):
        pass
    results = []
    for case in ("native_signed_zero", "object_signed_zero", "mutable_number", "native_strings", "nonempty_attrs", "numeric_index_revision",
                 "unfamiliar_frame", "unfamiliar_label", "unfamiliar_dtype"):
        frames = corpus()
        pair = list(frames)[-1]
        cell = None
        if case in ("native_signed_zero", "object_signed_zero"):
            frames[pair]["count"] = frames[pair]["count"].astype("object" if case == "object_signed_zero" else "float64")
            frames[pair].loc[335, "count"] = 0.0
        elif case == "mutable_number":
            frames[pair]["close"] = frames[pair]["close"].astype(object)
            cell = MutableNumber(frames[pair].loc[335, "close"])
            frames[pair].loc[335, "close"] = cell
        elif case == "native_strings":
            for frame in frames.values():
                for col in frame.columns[1:]:
                    frame[col] = frame[col].astype(str)
        elif case == "nonempty_attrs":
            frames[pair].attrs["ignored_callback"] = lambda: None
        elif case == "numeric_index_revision":
            frames[pair].index = pd.Index(np.arange(len(frames[pair]), dtype=np.int64))
        elif case == "unfamiliar_frame":
            frames[pair] = NativeFrameSubclass(frames[pair])
        elif case == "unfamiliar_label":
            frames[pair].rename(columns={"close": Label("close")}, inplace=True)
        elif case == "unfamiliar_dtype":
            frames[pair]["close"] = frames[pair]["close"].astype("Float64")
        expression = ("trades" if case.endswith("signed_zero") else
                      "trade_size" if case == "native_strings" else "ret_24h")
        a = bundle_module(core, original, candidate, c_root, "A", expression, frames)
        b = bundle_module(core, original, candidate, c_root, "B", expression, frames)
        base, cached = subject(a, frames), subject(b, frames)
        calls = count_evaluations(b)
        assert_exact(callback(base, frames[pair], pair), callback(cached, frames[pair], pair))
        if cell is not None:
            cell.value *= 3
        if case.endswith("signed_zero"):
            frames[pair].loc[335, "count"] = -0.0
        if case == "numeric_index_revision":
            frames[pair].index.values[0] = -1
        expected, observed = callback(base, frames[pair], pair), callback(cached, frames[pair], pair)
        assert_exact(expected, observed)
        if case.endswith("signed_zero"):
            assert expected.panel_score.iloc[335].hex() == observed.panel_score.iloc[335].hex() == "-0x0.0p+0"
        expected_calls = 1 if case == "native_strings" else 2
        assert calls[0] == expected_calls, (case, calls[0], expected_calls)
        results.append({"case": case, "status": "PASS", "evaluate_calls": calls[0]})
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--original-root", type=Path)
    parser.add_argument("--candidate-root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--c-adapter", type=Path, help="Exact already frozen experimental C source")
    parser.add_argument("--skip-unchanged-checks", action="store_true", help="Rerun native cache guards; other checks remain in the previous report")
    parser.add_argument("--arm", choices=("A", "B", "C"))
    args = parser.parse_args()
    args.output, args.candidate_root = args.output.resolve(), args.candidate_root.resolve()
    args.output.mkdir(parents=True, exist_ok=True)
    if args.original_root is None:
        args.original_root = args.output / "original"
        for name in PINS:
            path = args.original_root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(subprocess.check_output(["git", "show", BASELINE + ":" + name], cwd=args.candidate_root))
    args.original_root = args.original_root.resolve()
    pins = pin_sources(args.original_root)
    if args.arm:
        worker(args)
        return
    c_root = args.output / "c_source"
    c_source = args.c_adapter.read_bytes() if args.c_adapter else c_adapter(args.candidate_root).encode()
    for name, raw in (("tools/expression_panel.py", (args.candidate_root / "tools/expression_panel.py").read_bytes()),
                      ("producer/expression_panel_strategy.py", c_source)):
        path = c_root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
    source = {"script_sha256": sha(Path(__file__).read_bytes()), "original_commit": BASELINE,
              "original_sources": pins, "candidate_adapter_sha256": sha((args.candidate_root / "producer/expression_panel_strategy.py").read_bytes()),
              "candidate_core_sha256": sha((args.candidate_root / "tools/expression_panel.py").read_bytes()),
              "C_adapter_sha256": sha((c_root / "producer/expression_panel_strategy.py").read_bytes())}
    (args.output / "CODE_FREEZE.json").write_bytes(canonical(source))
    frames = corpus()
    raw_input = canonical({p: exact_frame(f) for p, f in frames.items()})
    compressed = gzip.compress(raw_input, mtime=0)
    (args.output / "input.json.gz").write_bytes(compressed)
    source.update(input_sha256=sha(raw_input), compressed_input_sha256=sha(compressed),
                  python=sys.version, numpy=np.__version__, pandas=pd.__version__,
                  sdk="IStrategy constructor-only stub; actual original/candidate callbacks; full SDK UNKNOWN")
    for arm in ("A", "B", "C"):
        subprocess.run([sys.executable, str(Path(__file__).resolve()), "--arm", arm,
                        "--output", str(args.output), "--original-root", str(args.original_root),
                        "--candidate-root", str(args.candidate_root)], check=True)
    results = {arm: json.loads((args.output / (arm + "_result.json")).read_bytes()) for arm in ("A", "B", "C")}
    for i in range(len(EXPRESSIONS)):
        expected = json.loads(gzip.decompress((args.output / ("A_output_" + str(i) + ".json.gz")).read_bytes()))
        for arm in ("B", "C"):
            actual = json.loads(gzip.decompress((args.output / (arm + "_output_" + str(i) + ".json.gz")).read_bytes()))
            assert actual == expected, ("full_frame_mismatch", arm, EXPRESSIONS[i])
    source["checks"] = ([] if args.skip_unchanged_checks else
                        verify(load_core(args.original_root), args.original_root, args.candidate_root, c_root))
    source["unchanged_checks_rerun"] = not args.skip_unchanged_checks
    source["native_cache_guard_checks"] = verify_native_cache_guard(
        load_core(args.original_root), args.original_root, args.candidate_root, c_root)
    source["results"] = results
    totals = {arm: {"wall_seconds": sum(r["wall_seconds"] for r in rows),
                    "cpu_seconds": sum(r["cpu_seconds"] for r in rows),
                    "rss_peak_kib": max(r["rss_peak_kib"] for r in rows),
                    "evaluate_calls": sum(r["evaluate_calls"] for r in rows)}
              for arm, rows in results.items()}
    for arm, row in totals.items():
        row["wall_speedup"] = totals["A"]["wall_seconds"] / row["wall_seconds"]
        row["callbacks_per_second"] = 180 / row["wall_seconds"]
    source["totals"] = totals
    source["correctness"] = "PASS_full_frames_exact_and_adversarial"
    source["performance_leader"] = min(totals, key=lambda arm: totals[arm]["wall_seconds"])
    source["twofold_speed_arms"] = [arm for arm in ("B", "C") if totals[arm]["wall_speedup"] >= 2]
    source["candidate"] = "REQUIRES_INDEPENDENT_REVIEW"
    source["unknown"] = ["fees/funding net return", "MDD", "live latency", "full SDK integration"]
    (args.output / "RESULT.json").write_bytes(canonical(source))
    print(json.dumps({"candidate": source["candidate"], "totals": totals, "input_sha256": source["input_sha256"]}, indent=2))


if __name__ == "__main__":
    main()
