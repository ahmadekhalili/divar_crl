import json
import os
import socket
from pathlib import Path
from urllib.parse import urlparse

import requests
from django.conf import settings
from django.db import models, transaction
from redis.exceptions import ResponseError

from central_logging import get_logger
from main.models import Apartment, Vila, ZaminKolangy
from main.redis_client import REDIS
from main.schemas import ApartmentItem, VilaItem, ZaminKolangyItem


logger = get_logger("web")
card_logger = get_logger("cards")

PROPERTY_TYPES = {
    "apartment": (ApartmentItem, Apartment),
    "zamin_kolangy": (ZaminKolangyItem, ZaminKolangy),
    "vila": (VilaItem, Vila),
}


def download_images(urls, uid):
    destination = settings.BASE_DIR / Path(
        os.environ["SCREENSHOT_IMAGE_PATH"].format(uid=uid)
    )
    destination.mkdir(parents=True, exist_ok=True)
    paths = []

    with requests.Session() as session:
        for url in urls:
            response = session.get(url, stream=True, timeout=10)
            response.raise_for_status()
            filename = Path(urlparse(url).path).name.replace("..", "_") or "unnamed"
            file_path = destination / filename
            with file_path.open("wb") as image:
                for chunk in response.iter_content(chunk_size=65536):
                    image.write(chunk)
            paths.append(str(file_path))

    return paths


def save_to_postgres(data, category):
    try:
        schema, model = PROPERTY_TYPES[category]
    except KeyError as error:
        raise ValueError(f"Unsupported property category: {category}") from error

    item = schema.model_validate(data)
    values = item.model_dump(exclude={"uid", "created_at", "updated_at"})
    if values["image_srcs"]:
        values["image_paths"] = download_images(values["image_srcs"], item.uid)

    for field in model._meta.concrete_fields:
        if values.get(field.name) is None and isinstance(
            field, (models.CharField, models.TextField)
        ):
            values[field.name] = ""

    with transaction.atomic():
        instance, _ = model.objects.update_or_create(uid=item.uid, defaults=values)

    return instance


def listen_redis():
    stream = "data_stream"
    group = "django_group"
    consumer = f"django-{socket.gethostname()}-{os.getpid()}"

    try:
        REDIS.xgroup_create(stream, group, id="0", mkstream=True)
    except ResponseError as error:
        if "BUSYGROUP" not in str(error):
            raise

    logger.info("Django Redis consumer started")

    while True:
        messages = REDIS.xreadgroup(
            group, consumer, {stream: ">"}, count=10, block=5000
        )
        for _, entries in messages:
            for message_id, entry in entries:
                try:
                    data = json.loads(entry["data"])
                    extra = json.loads(entry["file_crawl_extra"])
                    category = extra.pop("category")
                    instance = save_to_postgres(data, category)
                except Exception:
                    logger.exception("Failed to persist Redis message %s", message_id)
                    continue

                REDIS.xack(stream, group, message_id)
                if not settings.DEBUG:
                    REDIS.xdel(stream, message_id)
                card_logger.info(
                    "Saved %s uid=%s errors=%s warns=%s",
                    category,
                    instance.uid,
                    extra.get("file_errors", []),
                    extra.get("file_warns", []),
                )
