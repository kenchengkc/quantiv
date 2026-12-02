"""ML serving package for the backend.

Live forecasts use ``scripts/daily_score.py`` and authenticated snapshot inference.
Train with ``apps/ml/feature_engineering.py`` and ``apps/ml/model_trainer.py``.
"""

__all__ = ["pipeline_validation", "quantiles", "serving_pipeline", "training_split"]
