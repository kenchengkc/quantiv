# ADR 0002. Separate calendar estimates, evaluation and serving

## Calendar coverage

A calendar entry can have useful information even if no model or eligible straddle is available. The [display resolver](../../tools/frontend_data/display_forecast.py) chooses a forecast once and records its method, date and fallback reason. A display estimate from an individual contract’s implied volatility never fills the strict straddle field. Historical estimates never fill the ML field. When no estimate qualifies the UI can report that explicitly.

This separation lets ML score a verified price snapshot without a qualifying options pair. It also keeps [research cohorts](../RESEARCH_LAB.md) comparable when the UI changes. The [point-in-time tests](../../tools/tests/test_display_forecast_point_in_time.py) check what the resolver can use.

## Learning and release

A refit can use mature labels that informed model selection. Reusing those labels for an independent test would overstate the evidence for the refit. [Training](../../apps/ml/ml/training_split.py) records the temporal boundary. [Independent evaluation](../INDEPENDENT_MODEL_EVALUATION.md) binds evidence to a frozen candidate, so a later refit needs its own evaluation.

Verified historical inputs can support training during a live data outage. [Historical qualification](../HISTORICAL_ML_ADMISSION.md) still leaves current data, monitoring and activation checks in force. A model can qualify for a point forecast while its interval remains unavailable.

## Original design discussions

The [display estimates](https://github.com/kenchengkc/quantiv/blob/4ff40c73766e95ca6a8e1f65d304e187a53c691e/docs/superpowers/specs/2026-09-16-display-forecast-fallbacks-design.md), [independent options coverage](https://github.com/kenchengkc/quantiv/blob/4ff40c73766e95ca6a8e1f65d304e187a53c691e/docs/superpowers/specs/2026-09-17-independent-iv-and-ml-coverage-design.md) and [training design](https://github.com/kenchengkc/quantiv/blob/4ff40c73766e95ca6a8e1f65d304e187a53c691e/docs/superpowers/specs/2026-10-05-model-learning-architecture-design.md) explain the original tradeoffs. For current thresholds and fallback order, follow the linked implementation and tests.
