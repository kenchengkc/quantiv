import pytest

from ml.serving_pipeline import MLServingPipeline


def test_public_legacy_pipeline_constructor_is_explicitly_retired(tmp_path):
    with pytest.raises(RuntimeError, match=r"retired; use scripts/daily_score\.py"):
        MLServingPipeline(data_dir=str(tmp_path), models_dir=str(tmp_path))
