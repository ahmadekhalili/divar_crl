"""Local Django interface for the same pipelines used by the classifier CLI."""

import csv
import json
import logging
from collections import Counter
from ipaddress import ip_address
from pathlib import Path
from pickle import UnpicklingError
from threading import Lock

from django.conf import settings
from django.http import HttpRequest, JsonResponse
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from .src.config import Config, load_config
from .src.training.csv_input import csv_records

logger = logging.getLogger(__name__)
_training = Lock()


def _error(message: str, status: int = 400) -> JsonResponse:
    return JsonResponse({"error": message}, status=status)


def _summary(cfg: Config, raw: bytes) -> dict:
    label = cfg.params["dataset"]["label"]
    counts = Counter((row[label] or "").strip() for row in csv_records(cfg, raw))
    if not counts:
        raise ValueError("Empty dataset")
    return {"agency": counts[cfg.labels[0]], "private": counts[cfg.labels[1]]}


def _results(metadata: dict) -> dict:
    test = metadata["experiments"][metadata["primary"]]["test"]
    names = metadata["config"]["classes"]
    return {
        "agency": metadata["class_counts"][names["agency"]],
        "private": metadata["class_counts"][names["private"]],
        "macro_f1": test["macro_f1"],
        "matrix": test["confusion_matrix"],
        "ready": True,
    }


def _initial(cfg: Config) -> dict:
    state = {"ready": False, "agency": 0, "private": 0}
    if cfg.model.is_file():
        try:
            metadata = json.loads(
                cfg.model.with_suffix(".metadata.json").read_text(encoding="utf-8")
            )
            if metadata.get("hazm_version"):
                return _results(metadata)
        except (OSError, ValueError, KeyError, TypeError):
            pass
        state["error"] = "مدل ذخیره‌شده قابل استفاده نیست. دوباره آموزش دهید."
    elif cfg.dataset.is_file():
        try:
            state.update(_summary(cfg, cfg.dataset.read_bytes()), local=True)
        except (ValueError, csv.Error, OSError):
            pass
    return state


def _explain(exc: Exception) -> str:
    if isinstance(exc, (UnicodeError, csv.Error)):
        return "فایل خوانده نشد. یک فایل CSV با کدگذاری UTF-8 انتخاب کنید."
    if isinstance(exc, OSError):
        return "خواندن یا ذخیرهٔ فایل محلی ممکن نشد. دسترسی به پوشه را بررسی کنید."
    reasons = {
        "CSV requires": "ستون‌های شناسه، متن و برچسب را مطابق فایل نمونه بررسی کنید.",
        "Empty dataset": "فایل انتخاب‌شده هیچ آگهی‌ای ندارد.",
        "empty text": "متن یک یا چند آگهی خالی است. ردیف‌های خالی را اصلاح کنید.",
        "duplicate ID": "شناسهٔ هر آگهی باید یکتا و غیرخالی باشد.",
        "invalid label": "برچسب یک یا چند آگهی معتبر نیست. برچسب‌ها را بررسی کنید.",
        "unexpected extra": "تعداد ستون‌های بعضی ردیف‌ها بیشتر از سرستون‌هاست.",
        "Conflicting binary": "برای متن‌های یکسان برچسب‌های متفاوت ثبت شده است.",
        "Insufficient samples": "برای آموزش، آگهی‌های مستقل بیشتری از هر دو گروه لازم است.",
        "No valid group": "تعداد یا تنوع گروه‌ها برای ارزیابی کافی نیست.",
        "vocabulary": "متن‌ها برای یادگیری کافی نیستند. آگهی‌های بیشتری اضافه کنید.",
        "no terms remain": "متن‌ها برای یادگیری کافی نیستند. آگهی‌های بیشتری اضافه کنید.",
    }
    for reason, message in reasons.items():
        if reason in str(exc):
            return message
    return "پردازش انجام نشد. محتوای فایل و برچسب‌ها را بررسی کنید."


def _predict(cfg: Config, text: str) -> JsonResponse:
    from .src.models.artifacts import load_model
    from .src.prediction.inference import predict
    from .src.preprocessing.normalize import has_content

    if not has_content(text):
        return _error("ابتدا متن آگهی را وارد کنید.")
    if not cfg.model.is_file():
        return _error("هنوز مدلی آموزش ندیده است. ابتدا مدل را آموزش دهید.")
    try:
        model = load_model(cfg.model)
        if not model.metadata_.get("hazm_version"):
            return _error("مدل مربوط به نسخهٔ قبلی است. دوباره آموزش دهید.")
        result = predict(model, text)
    except (
        OSError,
        EOFError,
        UnpicklingError,
        KeyError,
        ValueError,
        TypeError,
        AttributeError,
        ImportError,
    ):
        return _error("مدل قابل استفاده نیست. دوباره آن را آموزش دهید.", 500)
    agency = model.metadata_["config"]["classes"]["agency"]
    label = "آگهی املاکی" if result["predicted_class"] == agency else "آگهی شخصی"
    if result.get("review_required"):
        label = "نیازمند بررسی"
    return JsonResponse({"label": label})


@never_cache
@require_http_methods(["GET", "POST"])
def classifier_view(request: HttpRequest):
    # This local tool can replace a model. Do not expose it to other hosts.
    if not ip_address(request.META.get("REMOTE_ADDR") or "0.0.0.0").is_loopback:
        return _error("این ابزار فقط روی همین رایانه در دسترس است.", 403)
    try:
        root = getattr(settings, "CLASSIFIER_ROOT", Path(__file__).resolve().parent)
        cfg = load_config(Path(root) / "configs" / "baseline.yaml")
        if request.method == "GET":
            return render(
                request, "description_classifier/classifier.html", {"state": _initial(cfg)}
            )

        action = request.POST.get("action")
        if action == "predict":
            return _predict(cfg, request.POST.get("text", ""))
        if action not in {"preview", "train"}:
            return _error("درخواست معتبر نیست.")
        file = request.FILES.get("dataset")
        if file is not None and not file.name.lower().endswith(".csv"):
            return _error("فقط فایل CSV قابل قبول است.")
        if file is None and (action == "preview" or request.POST.get("local") != "1"):
            return _error("ابتدا یک فایل CSV انتخاب کنید.")
        raw = file.read() if file is not None else None
        if action == "preview":
            return JsonResponse(_summary(cfg, raw))

        if not _training.acquire(blocking=False):
            return _error("آموزش دیگری در حال اجراست. کمی صبر کنید.", 409)
        try:
            from .src.training.experiments import train

            model = train(cfg, uploaded=raw)
            return JsonResponse(_results(model.metadata_))
        finally:
            _training.release()
    except (csv.Error, ValueError, OSError) as exc:
        return _error(_explain(exc))
    except Exception as exc:  # noqa: BLE001 - prevent Django DEBUG exposing raw text or local paths
        logger.error("Classifier request failed: %s", type(exc).__name__)
        return _error("عملیات انجام نشد. لطفاً دوباره تلاش کنید.", 500)
