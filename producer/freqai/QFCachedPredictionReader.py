"""Read original FreqAI predictions; a cache miss must never train or infer."""
from producer.freqai.QFMultiTargetRegressor import QFMultiTargetRegressor


class QFCachedPredictionReader(QFMultiTargetRegressor):
    def train(self, *args, **kwargs):
        raise ValueError('historical_prediction_cache_miss_no_training')

    fit = train

    def predict(self, *args, **kwargs):
        raise ValueError('historical_prediction_cache_miss_no_inference')
