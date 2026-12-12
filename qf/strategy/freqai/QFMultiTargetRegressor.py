"""Sklearn Ridge native multi-target; official FreqAI train/predict pipelines."""
import time
import logging
from sklearn.linear_model import Ridge
from freqtrade.freqai.base_models.BaseRegressionModel import BaseRegressionModel
from producer.freqai_research import record_prediction_metadata, export_loaded_affine


class QFMultiTargetRegressor(BaseRegressionModel):
    def extract_data_and_train_model(self, new_trained_timerange, pair, strategy, dk, data_load_timerange):
        # The SDK assigns the filename only after fit. Keep its actual timerange
        # on this training kitchen until its metadata is saved.
        dk._qf_native_fit_cutoff = new_trained_timerange.stopts
        return super().extract_data_and_train_model(new_trained_timerange, pair, strategy, dk, data_load_timerange)

    def fit(self, data_dictionary, dk, **kwargs):
        observation = None
        if self.live and self.config.get("dry_run") is True:
            try:
                from producer.freqai_fit_observation import (
                    FIT_METADATA, fitted_weights_sha256, observe_inputs, row_order_preserved,
                )

                dk.data.pop(FIT_METADATA, None)
                reset = not data_dictionary["train_features"].index.equals(data_dictionary["train_dates"].index)
                observation = observe_inputs(data_dictionary, cutoff=getattr(dk, "_qf_native_fit_cutoff", None),
                                             pair=dk.pair, training_source=__file__,
                                             row_order=reset and row_order_preserved(self.config, dk))
            except (AttributeError, ImportError, KeyError, OSError, TypeError, ValueError) as exc:
                logging.getLogger(__name__).warning("QF native fit evidence unavailable type=%s", type(exc).__name__)
        model = Ridge(**self.model_training_parameters)
        model.fit(data_dictionary["train_features"], data_dictionary["train_labels"],
            sample_weight=data_dictionary["train_weights"])
        if observation is not None:
            try:
                observation["fitted_weights_sha256"] = fitted_weights_sha256(
                    model.coef_.tolist(), model.intercept_.tolist())
            except (TypeError, ValueError) as exc:
                logging.getLogger(__name__).warning("QF native fit evidence unavailable type=%s", type(exc).__name__)
            else:
                dk.data[FIT_METADATA] = observation
        dk.data["extra_returns_per_train"]["qf_algorithm"] = "sklearn.Ridge"
        return model

    def predict(self, unfiltered_df, dk, **kwargs):
        result = super().predict(unfiltered_df, dk, **kwargs)
        record_prediction_metadata(self, dk, time.time() if self.live else 0)
        exported = export_loaded_affine(self, dk)
        status = (getattr(dk, "model_filename", ""), exported["status"], exported.get("reason"))
        if status != getattr(self, "_qf_affine_status", None):
            logging.getLogger(__name__).info("QF affine export %s", exported)
            self._qf_affine_status = status
        return result
