"""Native XGBoost multi-output; add audit metadata to native FreqAI storage."""
import time
from freqtrade.freqai.prediction_models.XGBoostRegressorMultiTarget import XGBoostRegressorMultiTarget


class QFMultiTargetRegressor(XGBoostRegressorMultiTarget):
    def fit(self, data_dictionary, dk, **kwargs):
        model = super().fit(data_dictionary, dk, **kwargs)
        dk.data["extra_returns_per_train"]["qf_model_version"] = dk.model_filename
        return model

    def predict(self, unfiltered_df, dk, **kwargs):
        result = super().predict(unfiltered_df, dk, **kwargs)
        dk.data["extra_returns_per_train"]["qf_recorded_at"] = time.time() if self.live else 0
        return result
