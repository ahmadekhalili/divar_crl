import csv
import json

import numpy as np
import pytest
from PIL import Image
from sklearn.model_selection import cross_val_predict
from sklearn.pipeline import Pipeline

from src.evaluate import evaluate
from src.evaluation.reports import evaluate_primary
from src.models.artifacts import load_model
from src.prediction.inference import predict
from src.training.data import audit_data
from src.training.experiments import train


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_training_serialization_and_reports(cfg, rows, write_data):
    write_data(rows)
    fitted = train(cfg)
    loaded = load_model(cfg.model)
    assert isinstance(loaded, Pipeline)
    text = "واسطه تماس نگیرد"
    result = predict(loaded, text)
    assert result == predict(fitted, text)
    assert result["predicted_class"] == loaded.predict([text])[0]
    assert result["decision_score"] == loaded.decision_function([text])[0]
    assert set(result) == {"predicted_class", "decision_score", "model_version", "review_required"}
    raw = ["مَـالِك ۱۲۳ متر\r\n\r\nميخواهم ✨✅..."]
    before = raw.copy()
    features = fitted["features"].transform(raw)
    restored = loaded["features"].transform(raw)
    assert (features != restored).nnz == 0
    assert predict(loaded, raw[0])["decision_score"] == fitted.decision_function(raw)[0]
    assert raw == before
    with pytest.raises(ValueError, match="empty"):
        predict(loaded, "\n  ")
    meta = read_json(cfg.model.with_suffix(".metadata.json"))
    assert len(meta["training_sha256"]) == 64
    assert meta["class_mapping"]["positive_margin"] == loaded.classes_[1]
    assert cfg.model.with_suffix(".config.yaml").exists()
    assert len(meta["test_indices"]) == 8
    vocab = loaded["features"].named_transformers["word"].vocabulary_
    assert "فقطناشناخته" not in vocab
    assert not any("metadata" in w or "secret" in w for w in vocab)
    for i in meta["test_indices"]:
        token = next(word for word in rows[i][1].split() if word.startswith("نشان"))
        assert token not in vocab
    assert any(token.startswith("نشان") for token in vocab)
    for filename, count in (("cross_validation_results.csv", 20), ("experiment_comparison.csv", 4)):
        with (cfg.reports / filename).open(encoding="utf-8-sig") as file:
            assert len(list(csv.DictReader(file))) == count
    with Image.open(cfg.reports / "confusion_matrix.png") as image:
        image.verify()
    for role, sign in (("agency", -1), ("private", 1)):
        report = read_json(cfg.reports / f"features_{role}.json")
        for branch in ("word", "char"):
            assert report[branch]
            assert all(f["coefficient"] * sign > 0 for f in report[branch])
    assert read_json(cfg.reports / "classification_report.json")["macro avg"]["support"] == 8
    assert evaluate(cfg) == meta["experiments"]["combined"]["test"]
    assert read_json(cfg.reports / "metrics.json")["model_version"] == result["model_version"]
    rows[0][1] += "!"
    write_data(rows)
    with pytest.raises(ValueError, match="hash"):
        evaluate(cfg)
    assert read_json(cfg.reports / "audit.json")["dataset_sha256"] == meta["dataset_sha256"]


def test_custom_columns_and_reversed_label_order(cfg, rows, write_data):
    names = {"agency": "broker", "private": "author", "unknown": "unclear"}
    cfg.params["classes"] = names
    cfg.params["dataset"].update(text="description", label="category", id="key", group="family")
    write_data(
        [[i, text, names[label], group] for i, text, label, group in rows],
        ["key", "description", "category", "family"],
    )
    model = train(cfg)
    assert model.metadata_["class_mapping"]["positive_margin"] == "broker"
    assert evaluate(cfg)["class_order"] == ["broker", "author"]
    agency = read_json(cfg.reports / "features_agency.json")
    assert agency["class"] == "broker"
    assert agency["word"][0]["coefficient"] > 0


def test_reproducibility(cfg, rows, write_data):
    write_data(rows)
    first, second = train(cfg), train(cfg)
    for key in (
        "train_indices",
        "test_indices",
        "validation_indices",
        "experiments",
        "fold_scores",
    ):
        assert first.metadata_[key] == second.metadata_[key]
    np.testing.assert_array_equal(first["classifier"].coef_, second["classifier"].coef_)


def test_review_threshold_and_grid_use_train_folds(cfg, rows, write_data):
    cfg.params["review"]["enabled"] = cfg.params["tuning"]["enabled"] = True
    write_data(rows)
    data, split = audit_data(cfg)
    model = train(cfg)
    assert len(model.metadata_["grid_search"]) == 4
    assert model.metadata_["primary"] == "combined_tuned"
    margins = cross_val_predict(
        model,
        data.texts[split.train],
        data.labels[split.train],
        cv=split.folds,
        method="decision_function",
    )
    expected = np.quantile(abs(margins), cfg.params["review"]["fraction"])
    assert model.metadata_["review_threshold"] == pytest.approx(expected)
    result = predict(load_model(cfg.model), "یک خانه")
    assert result["review_required"] == (abs(result["decision_score"]) <= expected)


def test_error_directions_and_raw_text(cfg, rows, write_data):
    write_data(rows)
    model = train(cfg)
    texts = [rows[0][1], rows[20][1]]
    predictions = model.predict(texts)
    opposite = {"private": "agency", "agency": "private"}
    labels = [opposite[p] for p in predictions]
    evaluate_primary(cfg, model, model.metadata_, texts, labels)
    errors = read_json(cfg.reports / "errors.json")
    for key, predicted in (("false_positives", "agency"), ("false_negatives", "private")):
        (item,) = errors[key]
        assert item["text"] in texts and "\n\n" in item["text"]
        assert item["actual_label"] == opposite[predicted]
        assert item["predicted_label"] == predicted
        assert item["decision_margin"] == model.decision_function([item["text"]])[0]
