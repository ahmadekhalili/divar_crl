from sklearn.pipeline import Pipeline

from ..preprocessing.normalize import has_content


def predict(model: Pipeline, text: str) -> dict:
    if not isinstance(text, str) or not has_content(text):
        raise ValueError("Advertisement text must not be empty.")
    score = float(model.decision_function([text])[0])
    metadata = model.metadata_
    result = {
        "predicted_class": str(model.classes_[int(score > 0)]),
        "decision_score": score,
        "model_version": metadata["model_version"],
    }
    threshold = metadata["review_threshold"]
    if threshold is not None:
        result["review_required"] = abs(score) <= threshold
    return result
