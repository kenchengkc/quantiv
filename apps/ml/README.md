# Quantiv ML

The `ml` package shares forecast logic between the [daily scoring job](../../scripts/daily_score.py) and the [FastAPI service](../backend/services/predict_service.py). The training scripts run from the checkout and stay outside the wheel.

- [Feature extraction](feature_engineering.py) builds historical examples with [point-in-time features](ml/causal_features.py).
- [Training](model_trainer.py) uses [chronological splits](ml/training_split.py) for selection. [Independent evaluation](../../docs/INDEPENDENT_MODEL_EVALUATION.md) records which labels were available to each candidate.
- [Serving](ml/serving_pipeline.py) uses the [signed bundle](ml/model_bundle.py) and its [admitted horizons and cohorts](ml/serving_capabilities.py).

The Railway image still includes the six-horizon models in `models/` for legacy serving. Keep new training outputs in the [artifact store](../../docs/MODEL_CONTROL_PLANE.md).

[Development setup and tests](../../CONTRIBUTING.md#data-and-forecasts) · [Coverage rules](../../docs/ML_FORECAST_COVERAGE.md) · [Rollback](../../docs/runbooks/MODEL_ROLLBACK.md)
