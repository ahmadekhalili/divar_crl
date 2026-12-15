"""Consistent scoring for validation folds and the locked test set."""

from sklearn.metrics import (
    accuracy_score,
    balanced_accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
)


def score(actual, predicted) -> dict[str, float]:
    return {
        "macro_f1": float(f1_score(actual, predicted, average="macro", zero_division=0)),
        "accuracy": float(accuracy_score(actual, predicted)),
        "balanced_accuracy": float(balanced_accuracy_score(actual, predicted)),
    }


def test_metrics(actual, predicted, labels: list[str]) -> dict:
    report = classification_report(
        actual, predicted, labels=labels, output_dict=True, zero_division=0
    )
    return {
        **score(actual, predicted),
        "class_order": labels,
        "confusion_matrix": confusion_matrix(actual, predicted, labels=labels).tolist(),
        "classification_report": report,
    }
