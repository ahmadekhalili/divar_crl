"""Fit and select on the training partition before scoring any test example."""

import logging

import numpy as np
from sklearn.base import clone
from sklearn.model_selection import GridSearchCV
from sklearn.pipeline import Pipeline

from ..config import Config
from ..evaluation.metrics import score, test_metrics
from ..evaluation.reports import evaluate_primary
from ..models.artifacts import metadata_for, save
from ..models.pipelines import baselines
from .data import audit_data, upload_path

logger = logging.getLogger(__name__)


def _validate(name, model, texts, labels, folds, review) -> tuple[list[dict], dict, float | None]:
    rows = []
    margins = np.empty(len(labels)) if review["enabled"] else None
    for fold, (train, valid) in enumerate(folds, 1):
        estimator = clone(model).fit(texts[train], labels[train])
        metrics = score(labels[valid], estimator.predict(texts[valid]))
        rows.append(
            {
                "experiment": name,
                "fold": fold,
                "train_size": len(train),
                "validation_size": len(valid),
                **metrics,
            }
        )
        if margins is not None:
            margins[valid] = estimator.decision_function(texts[valid])
    summary = {}
    for key in metrics:
        values = [row[key] for row in rows]
        summary[key] = {"mean": float(np.mean(values)), "std": float(np.std(values))}
    threshold = None
    if margins is not None:
        threshold = float(np.quantile(np.abs(margins), review["fraction"]))
    return rows, summary, threshold


def train(cfg: Config, *, uploaded: bytes | None = None) -> Pipeline:
    data, split = audit_data(cfg, uploaded)
    params = cfg.params
    texts, labels = data.texts[split.train], data.labels[split.train]
    models = baselines(params)
    primary = "combined"
    search = []
    if params["tuning"]["enabled"]:
        grid = GridSearchCV(
            models["combined"],
            {"classifier__C": params["tuning"]["C"]},
            scoring="f1_macro",
            cv=split.folds,
            refit=False,
            error_score="raise",
        )
        grid.fit(texts, labels)
        primary = "combined_tuned"
        models[primary] = clone(models["combined"]).set_params(**grid.best_params_)
        search = [
            {"C": c, "mean_macro_f1": float(mean), "std_macro_f1": float(std)}
            for c, mean, std in zip(
                params["tuning"]["C"],
                grid.cv_results_["mean_test_score"],
                grid.cv_results_["std_test_score"],
            )
        ]
        logger.info("Training CV selected C=%s", grid.best_params_["classifier__C"])

    fold_scores, experiments = [], {}
    threshold = None
    for name, model in models.items():
        logger.info("Validating and fitting %s", name)
        review = params["review"] if name == primary else {"enabled": False}
        rows, summary, cutoff = _validate(name, model, texts, labels, split.folds, review)
        if name == primary:
            threshold = cutoff
        fold_scores.extend(rows)
        model.fit(texts, labels)
        experiments[name] = {"validation": summary, "C": getattr(model["classifier"], "C", None)}
        logger.info(
            "%s CV macro F1 %.4f +/- %.4f",
            name,
            summary["macro_f1"]["mean"],
            summary["macro_f1"]["std"],
        )

    pipeline = models[primary]
    metadata = metadata_for(cfg, data, split, pipeline)
    metadata.update(
        primary=primary,
        experiments=experiments,
        fold_scores=fold_scores,
        review_threshold=threshold,
        grid_search=search,
    )
    test_x, test_y = data.texts[split.test], data.labels[split.test]
    for name, model in models.items():
        if name != primary:
            experiments[name]["test"] = test_metrics(test_y, model.predict(test_x), cfg.labels)
    result = evaluate_primary(cfg, pipeline, metadata, test_x, test_y)
    if uploaded is not None:
        source = upload_path(cfg, data.sha256)
        source.parent.mkdir(parents=True, exist_ok=True)
        if not source.exists():
            with source.open("xb") as out:
                out.write(uploaded)
        elif source.read_bytes() != uploaded:
            raise ValueError("Stored dataset hash mismatch.")
        metadata["uploaded"] = True
    save(cfg, pipeline, metadata)
    logger.info("Saved %s. Test macro F1 %.4f", cfg.model, result["macro_f1"])
    return pipeline
