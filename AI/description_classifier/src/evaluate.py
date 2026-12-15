"""Reproduce the saved model's evaluation on its original test partition."""

import logging

from . import cli_package
from .config import Config, run_cli
from .evaluation.reports import evaluate_primary
from .models.artifacts import load_model
from .training.data import load_holdout

logger = logging.getLogger(__name__)


def evaluate(cfg: Config) -> dict:
    model = load_model(cfg.model)
    metadata = model.metadata_
    if cfg.params != metadata["config"]:
        raise ValueError("Configuration changed since training. Use the original configuration.")
    texts, labels = load_holdout(cfg, metadata)
    result = evaluate_primary(cfg, model, metadata, texts, labels)
    logger.info("Test macro F1 %.4f. Reports saved to %s", result["macro_f1"], cfg.reports)
    return result


if __name__ == "__main__":
    cli_package()
    run_cli(evaluate, __doc__)
