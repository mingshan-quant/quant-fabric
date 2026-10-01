"""Synthetic runtime/causality check of fixed-renderer code, never market/OOS data."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile


def check_subprocess(python, artifact, class_name, root):
    command = [str(python), str(Path(__file__).resolve()), str(artifact), class_name]
    try:
        result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                timeout=45, text=True, cwd=root, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
        return json.loads(result.stdout) if result.returncode == 0 else {"passed": False, "reason": "runtime_check_failed"}
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return {"passed": False, "reason": "runtime_check_unavailable_or_timeout"}


def check(artifact, class_name):
    import numpy as np
    import pandas as pd
    spec = importlib.util.spec_from_file_location("native_development_fixture", artifact)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    cls = getattr(module, class_name)
    contract = cls.DSL_CONTRACT
    base = pd.date_range("2026-01-01", periods=512, freq="h", tz="UTC")
    results = []
    with tempfile.TemporaryDirectory(dir=Path(artifact).parent) as temporary:
        sidecar = Path(temporary) / "synthetic_sidecar.json"
        fields = contract["runtime_inputs"].get("sidecar_fields") or []
        rows = [{"timestamp_ms": int(stamp.value // 1000000), **{f: float(i + 1) for f in fields}}
                for i, stamp in enumerate(base)]
        sidecar.write_text(json.dumps({"schema_version": "quant_fabric_feature_sidecar_v2",
            "data_quality": {"missing_value_policy": "not_materialized_no_fill"}, "records": rows}))
        previous = os.environ.get("QF_RESEARCH_FEATURE_SIDECAR")
        os.environ["QF_RESEARCH_FEATURE_SIDECAR"] = str(sidecar)
        try:
            for unit in ("ms", "us", "ns"):
                frame = pd.DataFrame({"date": base.as_unit(unit), "open": np.arange(512) + 100.,
                    "high": np.arange(512) + 101., "low": np.arange(512) + 99.,
                    "close": np.arange(512) + 100., "volume": np.arange(512) + 1000.})
                for column in contract["runtime_inputs"].get("informative_columns", []):
                    frame[column] = np.arange(512) + 1.
                instance = cls(config={})
                observed = instance.populate_indicators(frame.copy(), {})
                instance.populate_entry_trend(observed.copy(), {})
                instance.populate_exit_trend(observed.copy(), {})
                changed = frame.copy()
                for column in changed.columns:
                    if column != "date":
                        changed.loc[256:, column] += 100000
                alternate = instance.populate_indicators(changed, {})
                names = [f["name"] for f in contract["features"]]
                pd.testing.assert_frame_equal(observed[names].iloc[:256], alternate[names].iloc[:256])
                results.append(observed[names])
            for result in results[1:]:
                pd.testing.assert_frame_equal(results[0], result)
        finally:
            if previous is None:
                os.environ.pop("QF_RESEARCH_FEATURE_SIDECAR", None)
            else:
                os.environ["QF_RESEARCH_FEATURE_SIDECAR"] = previous
    return {"passed": True, "date_units": ["ms", "us", "ns"], "future_prefix_unchanged": True,
            "market_data_read": False, "economic_evidence": False}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("artifact", type=Path)
    parser.add_argument("class_name")
    args = parser.parse_args()
    try:
        print(json.dumps(check(args.artifact, args.class_name)))
    except Exception:
        print(json.dumps({"passed": False, "reason": "synthetic_runtime_failed"}))
        raise SystemExit(1)
