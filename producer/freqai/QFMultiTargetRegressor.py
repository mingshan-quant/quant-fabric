"""Sklearn Ridge native multi-target; official FreqAI train/predict pipelines."""
import time
from sklearn.linear_model import Ridge
from freqtrade.freqai.base_models.BaseRegressionModel import BaseRegressionModel
from producer.freqai_research import record_prediction_metadata


class QFMultiTargetRegressor(BaseRegressionModel):
    def fit(self, data_dictionary, dk, **kwargs):
        model = Ridge(**self.model_training_parameters)
        model.fit(data_dictionary["train_features"], data_dictionary["train_labels"],
            sample_weight=data_dictionary["train_weights"])
        dk.data["extra_returns_per_train"]["qf_algorithm"] = "sklearn.Ridge"
        return model

    def predict(self, unfiltered_df, dk, **kwargs):
        result = super().predict(unfiltered_df, dk, **kwargs)
        record_prediction_metadata(self, dk, time.time() if self.live else 0)
        return result
