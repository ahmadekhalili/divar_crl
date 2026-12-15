"""Local-only reports. Error text and feature strings may contain personal data."""

from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from sklearn.pipeline import Pipeline

from ..config import Config, write_csv, write_json
from .metrics import test_metrics


def _draw_matrix(matrix: list[list[int]], labels: list[str], path: Path) -> None:
    image = Image.new("RGB", (580, 420), "white")
    draw = ImageDraw.Draw(image)
    label = ImageFont.load_default(size=20)
    value = ImageFont.load_default(size=32)
    draw.text((355, 35), "Predicted", "#172b40", font=label, anchor="mm")
    draw.text((75, 80), "Actual", "#172b40", font=label, anchor="mm")
    peak = max(map(max, matrix))
    for i, name in enumerate(labels):
        # The bundled font does not cover every script. Use the semantic role
        # when a custom label cannot be rendered in the available space.
        if not name.isascii() or draw.textlength(name, font=label) > 140:
            name = ("agency", "private")[i]
        draw.text((255 + 200 * i, 80), name, "#172b40", font=label, anchor="mm")
        draw.text((75, 175 + 145 * i), name, "#172b40", font=label, anchor="mm")
        for j, count in enumerate(matrix[i]):
            x, y = 255 + 200 * j, 175 + 145 * i
            scale = count / peak
            color = tuple(int(245 - scale * d) for d in (220, 150, 100))
            draw.rectangle((x - 98, y - 70, x + 98, y + 70), fill=color)
            draw.text(
                (x, y), str(count), "white" if scale > 0.6 else "#172b40", font=value, anchor="mm"
            )
    image.save(path)


def _features(cfg: Config, model: Pipeline) -> None:
    union, svm = model["features"], model["classifier"]
    for role, label in zip(("agency", "private"), cfg.labels):
        sign = 1 if label == svm.classes_[1] else -1
        report = {"class": label, "positive_margin_class": str(svm.classes_[1])}
        start = 0
        for branch, vectorizer in union.transformer_list:
            names = vectorizer.get_feature_names_out()
            coef = svm.coef_[0, start : start + len(names)]
            start += len(names)
            effect = sign * coef * union.transformer_weights[branch]
            order = np.argsort(-effect, kind="stable")[: cfg.params["output"]["top_features"]]
            report[branch] = [
                {
                    "ngram": str(names[i]),
                    "coefficient": float(coef[i]),
                    "class_weighted_effect": float(effect[i]),
                }
                for i in order
                if effect[i] > 0
            ]
        write_json(cfg.reports / f"features_{role}.json", report)


def _comparison(path: Path, metadata: dict) -> None:
    rows = []
    for name, result in metadata["experiments"].items():
        test = result["test"]
        row = {"experiment": name, "C": result["C"]}
        for metric, stats in result["validation"].items():
            row[f"cv_{metric}_mean"] = stats["mean"]
            row[f"cv_{metric}_std"] = stats["std"]
            row[f"test_{metric}"] = test[metric]
        rows.append(row)
    write_csv(path / "experiment_comparison.csv", list(rows[0]), rows)
    folds = metadata["fold_scores"]
    write_csv(path / "cross_validation_results.csv", list(folds[0]), folds)


def evaluate_primary(cfg: Config, model: Pipeline, metadata: dict, texts, labels) -> dict:
    """Evaluate the primary model after selection. Never refit on test inputs."""
    path = cfg.reports
    predicted = model.predict(texts)
    margins = model.decision_function(texts)
    result = test_metrics(labels, predicted, cfg.labels)
    primary = metadata["experiments"][metadata["primary"]]
    primary["test"] = result
    threshold = metadata["review_threshold"]
    if threshold is not None:
        result["review_count"] = int(np.sum(np.abs(margins) <= threshold))

    write_json(
        path / "metrics.json",
        {
            "model_version": metadata["model_version"],
            "primary": metadata["primary"],
            "validation": primary["validation"],
            "review_threshold": threshold,
            **result,
        },
    )
    write_json(path / "classification_report.json", result["classification_report"])
    _draw_matrix(result["confusion_matrix"], cfg.labels, path / "confusion_matrix.png")
    errors = {"false_positives": [], "false_negatives": []}
    for text, actual, pred, margin in zip(texts, labels, predicted, margins):
        if actual != pred:
            key = "false_positives" if pred == cfg.labels[0] else "false_negatives"
            errors[key].append(
                {
                    "text": text,
                    "actual_label": actual,
                    "predicted_label": pred,
                    "decision_margin": float(margin),
                }
            )
    write_json(
        path / "errors.json",
        {
            "positive_class": cfg.labels[0],
            "positive_margin_class": str(model.classes_[1]),
            **errors,
        },
    )
    _comparison(path, metadata)
    _features(cfg, model)
    return result
