"""Compatibility entry point for the retired correction pipeline."""


class MLServingPipeline:
    def __init__(self, data_dir: str = "data", models_dir: str = "models"):
        raise RuntimeError(
            "The legacy correction pipeline is retired; use scripts/daily_score.py "
            "with verified source controls and authenticated snapshot inference."
        )


def main():
    MLServingPipeline()


if __name__ == "__main__":
    main()
