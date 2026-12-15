"""Exercise the reusable Django app without the host project or a database."""

import django
import pytest
import yaml
from django.contrib.staticfiles import finders
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, override_settings
from django.urls import resolve, reverse

from src import cli_package
from src.evaluate import evaluate
from src.models.artifacts import load_model
from src.prediction.inference import predict


@pytest.fixture
def client(cfg, monkeypatch):
    app = cli_package().removesuffix(".src")
    monkeypatch.setenv("DJANGO_SETTINGS_MODULE", f"{app}.local_settings")
    django.setup()
    config = cfg.root / "configs" / "baseline.yaml"
    config.parent.mkdir()
    config.write_text(yaml.safe_dump(cfg.params), encoding="utf-8")
    with override_settings(CLASSIFIER_ROOT=cfg.root, ALLOWED_HOSTS=["testserver"]):
        assert reverse("classifier") == "/classifier/"
        assert resolve("/classifier/").func.__module__ == f"{app}.classifier_view"
        yield Client()


def test_no_auto_training_or_remote_access(client, cfg):
    page = client.get("/classifier/")
    assert page.status_code == 200
    assert 'dir="rtl"' in page.content.decode()
    assert "آموزش و ارزیابی" in page.content.decode()
    assert "تشخیص آگهی" in page.content.decode()
    for extension in ("css", "js"):
        asset = f"description_classifier/classifier.{extension}"
        assert finders.find(asset)
        assert asset in page.content.decode()
    assert client.get("/classifier/", REMOTE_ADDR="192.0.2.1").status_code == 403
    assert (
        Client(enforce_csrf_checks=True).post("/classifier/", {"action": "train"}).status_code
        == 403
    )
    assert not cfg.model.exists()
    result = client.post("/classifier/", {"action": "predict", "text": "خانه"})
    assert result.status_code == 400
    assert "آموزش" in result.json()["error"]


def test_uploaded_training_and_inference(client, cfg, rows, write_data):
    write_data(rows)
    original = cfg.dataset.read_bytes()
    write_data([])
    local = cfg.dataset.read_bytes()

    def post(action, raw):
        file = SimpleUploadedFile("ads.csv", raw, content_type="text/csv")
        return client.post("/classifier/", {"action": action, "dataset": file})

    assert post("preview", original).json() == {"agency": 20, "private": 20}
    assert not cfg.model.exists()
    response = post("train", original)
    assert response.status_code == 200
    model = load_model(cfg.model)
    assert cfg.dataset.read_bytes() == local
    assert next((cfg.dataset.parent / "uploads").glob("*.csv")).read_bytes() == original
    assert response.json()["matrix"] == evaluate(cfg)["confusion_matrix"]
    assert client.get("/classifier/").status_code == 200
    text = "مَـالِك هستم\r\n\r\n  كسي تماس نگیرد...✨✅"
    result = predict(model, text)
    expected = {"agency": "آگهی املاکی", "private": "آگهی شخصی"}[result["predicted_class"]]
    if result["review_required"]:
        expected = "نیازمند بررسی"
    assert client.post("/classifier/", {"action": "predict", "text": text}).json() == {
        "label": expected
    }
    error = post("train", b"id,text,label\n1,test,other\n")
    assert "برچسب" in error.json()["error"]
    assert load_model(cfg.model).metadata_["model_version"] == model.metadata_["model_version"]


@pytest.mark.parametrize(
    "data, message",
    [
        ({"action": "predict", "text": "  \n"}, "متن"),
        ({"action": "train"}, "انتخاب"),
        ({"action": "preview", "dataset": SimpleUploadedFile("x.csv", b"bad,header\n")}, "ستون"),
        ({"action": "train", "dataset": SimpleUploadedFile("x.csv", b"\xff\xee")}, "UTF-8"),
    ],
)
def test_persian_form_errors(client, data, message):
    response = client.post("/classifier/", data)
    assert response.status_code == 400
    assert message in response.json()["error"]
