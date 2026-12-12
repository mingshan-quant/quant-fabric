"""Bind the actual Ridge fit inputs and output inside FreqAI's native metadata."""

from pathlib import Path
import math
import re

from producer.freqai_research import AFFINE_FEATURES, AFFINE_LABELS, HORIZONS, digest


FIT_METADATA = "qf_native_ridge_fit_v1"
_SHA256 = re.compile(r"[0-9a-f]{64}\Z")


def _matrix_ref(value, columns):
    import numpy as np

    matrix = np.asarray(value)
    if matrix.dtype != np.dtype("float64") or not np.isfinite(matrix).all():
        raise ValueError("native_fit_finite_float64")
    packed = np.ascontiguousarray(matrix, dtype="<f8")
    return {"sha256": digest(packed.tobytes()), "shape": list(packed.shape), "columns": list(columns)}


def row_order_preserved(config, kitchen):
    """Match the pinned SDK's no-split, no-shuffle, row-preserving transform path."""
    from datasieve.pipeline import Pipeline
    from datasieve.transforms import SKLearnWrapper, VarianceThreshold
    from sklearn.preprocessing import MinMaxScaler

    freqai = config["freqai"]
    split, features = freqai["data_split_parameters"], freqai["feature_parameters"]
    features_pipe, labels_pipe = kitchen.feature_pipeline, kitchen.label_pipeline
    if (split.get("test_size") != 0 or split.get("shuffle") is not False
            or features.get("shuffle_after_split") is not False or features.get("reverse_train_test_order")
            or type(features_pipe) is not Pipeline or type(labels_pipe) is not Pipeline
            or [name for name, _ in features_pipe.steps] != ["const", "scaler"]
            or [name for name, _ in labels_pipe.steps] != ["scaler"]
            or any(features_pipe.fitparams.values()) or any(labels_pipe.fitparams.values())):
        return False
    feature_selector = features_pipe.steps[0][1]
    scalers = (features_pipe.steps[1][1], labels_pipe.steps[0][1])
    return (type(feature_selector) is VarianceThreshold
            and all(type(wrapper) is SKLearnWrapper and type(wrapper._skl) is MinMaxScaler for wrapper in scalers))


def observe_inputs(data, *, cutoff, pair, training_source, row_order=False):
    """Capture the SDK's actual transformed inputs before the estimator fits."""
    import pandas as pd

    features = data["train_features"]
    labels = data["train_labels"]
    weights = data["train_weights"]
    dates = data["train_dates"]
    n = len(features)
    index_aligned = features.index.equals(dates.index)
    positional = (row_order and features.index.equals(pd.RangeIndex(n)) and len(dates) == n)
    if (n == 0 or list(features.columns) != list(AFFINE_FEATURES) or list(labels.columns) != list(AFFINE_LABELS)
            or not features.index.is_unique or not features.index.equals(labels.index)
            or not (index_aligned or positional)):
        raise ValueError("native_fit_input_alignment")
    written = pd.DatetimeIndex(dates)
    if written.tz is None or written.hasnans or not written.is_monotonic_increasing or not written.is_unique:
        raise ValueError("native_fit_time_order")
    first = written[0].timestamp()
    last = written[-1].timestamp()
    # Feature candles are stamped at their opens. The furthest label uses the
    # close of the candle max(HORIZONS) minutes later.
    if type(cutoff) is not int or not 0 < first <= last or last + (max(HORIZONS) + 1) * 60 > cutoff:
        raise ValueError("native_fit_label_unmatured")
    x = _matrix_ref(features, AFFINE_FEATURES)
    y = _matrix_ref(labels, AFFINE_LABELS)
    w = _matrix_ref(weights, ())
    if w["shape"] != [n]:
        raise ValueError("native_fit_weight_alignment")
    ticks = written.tz_convert("UTC").as_unit("ns").asi8.astype("<i8", copy=False)
    return {"schema_version": 1, "pair": pair, "trained_cutoff": cutoff,
            "first_candle_open": written[0].isoformat(), "last_candle_open": written[-1].isoformat(),
            "dates_sha256": digest(ticks.tobytes()), "features": x, "labels": y, "weights": w,
            "date_alignment": "SHARED_INDEX" if index_aligned else "PINNED_SDK_ROW_ORDER",
            "observer_source_sha256": digest(Path(__file__).read_bytes()),
            "training_source_sha256": digest(Path(training_source).read_bytes())}


def fitted_weights_sha256(coefficients, intercept):
    """Use the public affine export's coefficient and intercept representation."""
    return digest({"coefficients": coefficients, "intercept": intercept})


def verified_fit(metadata_raw, export, *, observer_source_sha256):
    """Verify the original metadata bytes against one exported native model.

    Callers must separately establish custody of the training output. Incoming
    strategy packages, copied metadata and export hashes do not grant custody.
    """
    import json

    if export.get("export_sha256") != digest({k: v for k, v in export.items() if k != "export_sha256"}):
        raise ValueError("native_fit_export_digest")
    ref = export["native_files"]["metadata"]
    if (len(metadata_raw) != ref["bytes"] or digest(metadata_raw) != ref["sha256"]
            or ref["filename"] != export["model_version"] + "_metadata.json"):
        raise ValueError("native_fit_metadata_binding")
    native = json.loads(metadata_raw)
    proof = native.get(FIT_METADATA)
    if not isinstance(proof, dict) or proof.get("schema_version") != 1:
        raise ValueError("native_fit_metadata_absent")
    if (proof.get("pair") != export["pair"] or proof.get("trained_cutoff") != export["trained_timestamp"]
            or proof.get("observer_source_sha256") != observer_source_sha256
            or not _SHA256.fullmatch(observer_source_sha256)
            or proof.get("training_source_sha256") != export["sources"]["freqai/QFMultiTargetRegressor.py"]
            or native.get("model_filename") != export["model_version"]
            or native.get("training_features_list") != export["features"]
            or native.get("label_list") != export["targets"]
            or proof.get("fitted_weights_sha256") != fitted_weights_sha256(export["coefficients"], export["intercept"])):
        raise ValueError("native_fit_export_binding")
    n = proof["weights"]["shape"][0]
    if (type(n) is not int or n < 1 or proof["weights"]["shape"] != [n]
            or proof.get("date_alignment") not in ("SHARED_INDEX", "PINNED_SDK_ROW_ORDER")
            or proof["features"]["shape"] != [n, len(AFFINE_FEATURES)]
            or proof["labels"]["shape"] != [n, len(AFFINE_LABELS)]
            or proof["features"]["columns"] != list(AFFINE_FEATURES)
            or proof["labels"]["columns"] != list(AFFINE_LABELS)
            or proof["weights"]["columns"] != []
            or not all(_SHA256.fullmatch(p) for p in (proof["dates_sha256"],
                       *(proof[k]["sha256"] for k in ("features", "labels", "weights"))))):
        raise ValueError("native_fit_input_binding")
    from datetime import datetime

    first = datetime.fromisoformat(proof["first_candle_open"])
    last = datetime.fromisoformat(proof["last_candle_open"])
    if (first.tzinfo is None or last.tzinfo is None or not 0 < first.timestamp() <= last.timestamp()
            or not math.isfinite(last.timestamp())
            or last.timestamp() + (max(HORIZONS) + 1) * 60 > proof["trained_cutoff"]):
        raise ValueError("native_fit_label_unmatured")
    return proof
