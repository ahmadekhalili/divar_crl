"""Store the fitted Pipeline with the information needed to replay evaluation."""

import hashlib
import json
import platform
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path

import joblib
import sklearn
import yaml
from sklearn.pipeline import Pipeline

from ..config import Config, write_json
from ..training.data import Dataset
from ..training.splits import Split


def metadata_for(cfg: Config, data: Dataset, split: Split, model: Pipeline) -> dict:
    rows = list(zip(data.texts[split.train], data.labels[split.train]))
    digest = hashlib.sha256(json.dumps(rows, ensure_ascii=False).encode()).hexdigest()
    now = datetime.now(UTC)
    return {
        "model_version": f"{now:%Y%m%dT%H%M%S%fZ}-{digest[:12]}",
        "trained_at_utc": now.isoformat(),
        "python_version": platform.python_version(),
        "sklearn_version": sklearn.__version__,
        "hazm_version": version("hazm"),
        "class_counts": {label: int((data.labels == label).sum()) for label in cfg.labels},
        "dataset_sha256": data.sha256,
        "training_sha256": digest,
        "class_mapping": {
            "negative_margin": str(model.classes_[0]),
            "positive_margin": str(model.classes_[1]),
        },
        "unknown_count": data.unknown_count,
        "train_indices": split.train.tolist(),
        "test_indices": split.test.tolist(),
        "validation_indices": [split.train[b].tolist() for _, b in split.folds],
        "config": cfg.params,
    }


def save(cfg: Config, pipeline: Pipeline, metadata: dict) -> None:
    path = cfg.model
    path.parent.mkdir(parents=True, exist_ok=True)
    pipeline.metadata_ = metadata
    temporary = path.with_suffix(".joblib.tmp")
    joblib.dump(pipeline, temporary, compress=3)
    temporary.replace(path)
    write_json(path.with_suffix(".metadata.json"), metadata)
    path.with_suffix(".config.yaml").write_text(
        yaml.safe_dump(cfg.params, sort_keys=False, allow_unicode=True), encoding="utf-8"
    )


def load_model(path: Path) -> Pipeline:
    """Only load trusted, locally generated joblib files."""
    model = joblib.load(path)
    if not isinstance(model, Pipeline) or not hasattr(model, "metadata_"):
        raise ValueError("Expected a fitted advertisement classifier with metadata.")
    return model
