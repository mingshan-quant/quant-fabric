import json
from pathlib import Path
from types import SimpleNamespace
import unittest

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge

from producer.freqai_fit_observation import FIT_METADATA, fitted_weights_sha256, observe_inputs, verified_fit
from qf.research.freqai_research import AFFINE_FEATURES, AFFINE_LABELS, digest


class NativeFitObservation(unittest.TestCase):
    def setUp(self):
        random = np.random.default_rng(1498)
        dates = pd.Series(pd.date_range("2026-11-26T12:00Z", periods=96, freq="min"))
        features = pd.DataFrame(random.normal(size=(96, 7)), columns=AFFINE_FEATURES)
        labels = pd.DataFrame(features.to_numpy() @ random.normal(size=(7, 4)), columns=AFFINE_LABELS)
        self.data = dict(train_features=features, train_labels=labels,
                         train_dates=dates, train_weights=np.linspace(0.8, 1.0, 96))
        self.cutoff = int(dates.iloc[-1].timestamp()) + 241 * 60
        self.pair = "ETH/USDT:USDT"

    def observe(self, data=None, cutoff=None):
        return observe_inputs(self.data if data is None else data, pair=self.pair, training_source=__file__,
                              cutoff=self.cutoff if cutoff is None else cutoff)

    def test_exact_fit_metadata_is_bound_to_export_and_rejects_replaced_weights(self):
        observed = self.observe()
        fitted = Ridge(alpha=1.0, solver="lsqr").fit(
            self.data["train_features"], self.data["train_labels"], sample_weight=self.data["train_weights"])
        weights = fitted.coef_.tolist()
        intercept = fitted.intercept_.tolist()
        observed["fitted_weights_sha256"] = fitted_weights_sha256(weights, intercept)
        version = f"cb_eth_{self.cutoff}"
        metadata = json.dumps({"model_filename": version, "training_features_list": list(AFFINE_FEATURES),
                               "label_list": list(AFFINE_LABELS), FIT_METADATA: observed}).encode()
        export = dict(pair=self.pair, trained_timestamp=self.cutoff, model_version=version,
                      features=list(AFFINE_FEATURES), targets=list(AFFINE_LABELS),
                      coefficients=weights, intercept=intercept,
                      sources={"freqai/QFMultiTargetRegressor.py": digest(Path(__file__).read_bytes())},
                      native_files={"metadata": {"filename": version + "_metadata.json", "bytes": len(metadata),
                                                 "sha256": digest(metadata)}})
        export["export_sha256"] = digest(export)
        observer = observed["observer_source_sha256"]
        self.assertEqual(verified_fit(metadata, export, observer_source_sha256=observer), observed)
        false_export = dict(export, coefficients=[[-value for value in row] for row in weights])
        false_export["export_sha256"] = digest({k: v for k, v in false_export.items() if k != "export_sha256"})
        with self.assertRaisesRegex(ValueError, "native_fit_export_binding"):
            verified_fit(metadata, false_export, observer_source_sha256=observer)
        with self.assertRaisesRegex(ValueError, "native_fit_export_binding"):
            verified_fit(metadata, export, observer_source_sha256="a" * 64)
        with self.assertRaisesRegex(ValueError, "native_fit_metadata_binding"):
            verified_fit(metadata + b" ", export, observer_source_sha256=observer)

    def test_unmatured_labels_and_misaligned_dates_cannot_attest(self):
        with self.assertRaisesRegex(ValueError, "native_fit_label_unmatured"):
            self.observe(cutoff=self.cutoff - 1)
        shifted = dict(self.data, train_dates=self.data["train_dates"].iloc[1:])
        with self.assertRaisesRegex(ValueError, "native_fit_input_alignment"):
            self.observe(data=shifted)

    def test_fit_inputs_cover_labels_weights_dates_and_feature_order(self):
        original = self.observe()
        for name in ("labels", "weights"):
            perturbed = dict(self.data)
            perturbed["train_" + name] = perturbed["train_" + name] * 1.01
            self.assertNotEqual(self.observe(perturbed)[name]["sha256"], original[name]["sha256"])
        shifted = dict(self.data, train_dates=self.data["train_dates"] - pd.Timedelta(minutes=1))
        self.assertNotEqual(self.observe(shifted)["dates_sha256"], original["dates_sha256"])
        features = self.data["train_features"]
        with self.assertRaisesRegex(ValueError, "native_fit_input_alignment"):
            self.observe(dict(self.data, train_features=features[features.columns[::-1]]))

    def test_existing_model_fit_keeps_working_without_mature_evidence(self):
        from producer.freqai.QFMultiTargetRegressor import QFMultiTargetRegressor

        instance = SimpleNamespace(live=True, config={"dry_run": True},
                                   model_training_parameters={"alpha": 1.0, "solver": "lsqr"})
        kitchen = SimpleNamespace(pair=self.pair, data={"extra_returns_per_train": {}},
                                  _qf_native_fit_cutoff=self.cutoff)
        model = QFMultiTargetRegressor.fit(instance, self.data, kitchen)
        self.assertEqual(kitchen.data[FIT_METADATA]["fitted_weights_sha256"],
                         fitted_weights_sha256(model.coef_.tolist(), model.intercept_.tolist()))
        kitchen._qf_native_fit_cutoff -= 1
        with self.assertLogs("producer.freqai.QFMultiTargetRegressor", level="WARNING"):
            ordinary = QFMultiTargetRegressor.fit(instance, self.data, kitchen)
        self.assertNotIn(FIT_METADATA, kitchen.data)
        np.testing.assert_array_equal(ordinary.coef_, model.coef_)

    def test_sdk_normalized_index_is_accepted_only_on_a_row_preserving_recipe(self):
        from datasieve.pipeline import Pipeline
        from datasieve.transforms import SKLearnWrapper, VarianceThreshold
        from sklearn.preprocessing import MinMaxScaler
        from producer.freqai.QFMultiTargetRegressor import QFMultiTargetRegressor

        config = dict(dry_run=True, freqai=dict(data_split_parameters=dict(test_size=0, shuffle=False),
                      feature_parameters=dict(shuffle_after_split=False)))
        instance = SimpleNamespace(live=True, config=config, model_training_parameters={"alpha": 1.0})
        feature_pipeline = Pipeline([("const", VarianceThreshold(threshold=0)),
                                     ("scaler", SKLearnWrapper(MinMaxScaler()))])
        label_pipeline = Pipeline([("scaler", SKLearnWrapper(MinMaxScaler()))])
        kitchen = SimpleNamespace(pair=self.pair, data={"extra_returns_per_train": {}},
                                  feature_pipeline=feature_pipeline, label_pipeline=label_pipeline,
                                  _qf_native_fit_cutoff=self.cutoff)
        dates = self.data["train_dates"].copy()
        dates.index = pd.RangeIndex(900, 900 + len(dates))
        inputs = dict(self.data, train_dates=dates)
        QFMultiTargetRegressor.fit(instance, inputs, kitchen)
        self.assertEqual(kitchen.data[FIT_METADATA]["date_alignment"], "PINNED_SDK_ROW_ORDER")
        config["freqai"]["feature_parameters"]["shuffle_after_split"] = True
        with self.assertLogs("producer.freqai.QFMultiTargetRegressor", level="WARNING"):
            QFMultiTargetRegressor.fit(instance, inputs, kitchen)
        self.assertNotIn(FIT_METADATA, kitchen.data)
