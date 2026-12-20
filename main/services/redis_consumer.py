"""At-least-once Redis delivery with idempotent PostgreSQL persistence."""

import json
import os
import re
import socket
import threading
from datetime import datetime, timezone as datetime_timezone
from time import monotonic, time
from uuid import uuid4

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import close_old_connections, connections, models, transaction
from django.db.utils import InterfaceError, OperationalError, ProgrammingError
from django.utils import timezone
from redis.exceptions import RedisError, ResponseError
from pydantic import ValidationError as PayloadValidationError

from central_logging import get_logger
from main.models import Apartment, Vila, ZaminKolangy
from main.redis_client import REDIS, save_result_key
from main.schemas import ApartmentItem, VilaItem, ZaminKolangyItem
from main.listing_integrity import CriticalListingError, required_listing_data
from main.card_logging import card_result_line
from main.prices import PRICE_FIELDS, parse_toman_v1


logger = get_logger("web")
card_logger = get_logger("cards")
STREAM_TRIM_BATCH = 500

PROPERTY_TYPES = {
    "apartment": (ApartmentItem, Apartment),
    "zamin_kolangy": (ZaminKolangyItem, ZaminKolangy),
    "vila": (VilaItem, Vila),
}

# XADD must succeed before acknowledgement. Preserve the source for other groups.
DEAD_LETTER_SCRIPT = """
local pending = redis.call('XPENDING', KEYS[1], ARGV[1], ARGV[2], ARGV[2], 1)
if #pending == 0 or pending[1][2] ~= ARGV[3] then return 0 end
redis.call('XADD', KEYS[2], '*',
    'source_stream', KEYS[1], 'source_id', ARGV[2],
    'data', ARGV[4], 'file_crawl_extra', ARGV[5],
    'error', ARGV[6], 'deliveries', ARGV[7], 'failed_at', ARGV[8])
return redis.call('XACK', KEYS[1], ARGV[1], ARGV[2])
"""


def message_list(value):
    if value is None:
        return []
    return [str(item) for item in value] if isinstance(value, list) else [str(value)]


def save_to_postgres(data, category, extra=None, received_at=None):
    try:
        schema, model = PROPERTY_TYPES[category]
    except (KeyError, TypeError) as error:
        raise ValueError(f"Unsupported property category: {category}") from error

    raw_data = json.loads(json.dumps(data, default=str))
    data = required_listing_data(data)
    extra = extra or {}
    errors = message_list(extra.get("file_errors"))
    warnings = message_list(extra.get("file_warns"))
    # Crawl schemas are raw text drafts. Normalize prices before validation and
    # restore Decimal values for the database; never pass through binary floats.
    for name in PRICE_FIELDS:
        try:
            amount = parse_toman_v1(data.get(name))
        except ValueError as error:
            amount = None
            errors.append(f"{name}: {error}; original retained in raw_data")
        data[name] = format(amount, "f") if amount is not None else None
    if len(data["title"]) > 255:
        warnings.append("title truncated to 255 characters; full value retained in raw_data")
        data["title"] = data["title"][:255]
    defaults = {
        "is_ejare": settings.IS_EJARE,
        "created_at": received_at or timezone.now(),
        "url": f"https://divar.ir/v/{data['uid']}",
    }
    if not data.get("created_at"):
        data["created_at"] = defaults["created_at"]
    # Optional malformed fields must not discard a card with valid title/uid.
    # Preserve every original value, and replace only rejected typed values.
    for _ in range(len(schema.model_fields) + 1):
        try:
            item = schema.model_validate(data)
            break
        except PayloadValidationError as error:
            for problem in error.errors():
                name = problem["loc"][0]
                if name in ("uid", "title") or name not in schema.model_fields:
                    raise
                errors.append(f"{name}: {problem['msg']}; original retained in raw_data")
                if name in defaults:
                    data[name] = defaults[name]
                else:
                    data.pop(name, None)
    else:
        raise ValueError("Could not normalize optional listing fields")
    uid = item.uid
    values = item.model_dump(exclude={"uid", "created_at", "updated_at"})
    for name in PRICE_FIELDS:
        values[name] = parse_toman_v1(values.get(name))
    expected = ["metraj", "rough_time", "rough_time_update", "rough_address"]
    expected.extend(["vadie", "ejare"] if item.is_ejare else ["total_price", "price_per_meter"])
    if category in ("apartment", "vila"):
        expected.extend(["age", "otagh"])
    if category == "vila":
        expected.append("zamin_metraj")
    for name in expected:
        if values.get(name) in (None, "") and not any(message.startswith(name + ":") for message in errors):
            warnings.append(f"{name}: not available in extracted data")
    crawled_at = item.updated_at or item.created_at
    if timezone.is_naive(crawled_at):
        crawled_at = timezone.make_aware(crawled_at)
    values["last_crawled_at"] = crawled_at
    values["raw_data"] = raw_data
    if not values["image_paths"]:
        # CDN availability must not gate persistence. Preserve previous downloads.
        values.pop("image_paths")

    for field in model._meta.concrete_fields:
        if field.name in values and values[field.name] is None and isinstance(
            field, (models.CharField, models.TextField)
        ):
            values[field.name] = ""

    candidate = model(uid=uid, **values)
    for field in model._meta.concrete_fields:
        if field.name not in values or field.name in ("raw_data", "last_crawled_at"):
            continue
        try:
            field.clean(values[field.name], candidate)
        except ValidationError as error:
            errors.append(f"{field.name}: {'; '.join(error.messages)}; original retained in raw_data")
            if isinstance(field, (models.CharField, models.TextField)):
                if field.name == "url":
                    values[field.name] = defaults["url"]
                else:
                    values[field.name] = str(values[field.name] or "")[:field.max_length or None]
            elif field.null:
                values[field.name] = None
            else:
                values[field.name] = field.get_default()
    values["crawl_errors"] = list(dict.fromkeys(errors))
    values["crawl_warnings"] = list(dict.fromkeys(warnings))
    candidate = model(uid=uid, **values)
    candidate.full_clean(validate_unique=False, validate_constraints=False)
    with transaction.atomic():
        instance, created = model.objects.select_for_update().get_or_create(
            uid=uid, defaults=values
        )
        if not created and (
            instance.last_crawled_at is None or crawled_at > instance.last_crawled_at
        ):
            for name, value in values.items():
                setattr(instance, name, value)
            instance.save(update_fields=[*values, "updated_at"])
    instance._crawl_event_created = created
    instance._crawl_event_errors = values["crawl_errors"]
    instance._crawl_event_warnings = values["crawl_warnings"]
    return instance


class RedisPostgresWorker:
    def __init__(self, client=None, stop_event=None):
        self.client = client if client is not None else REDIS
        self.stop_event = stop_event if stop_event is not None else threading.Event()
        self.stream = settings.CRAWL_STREAM
        self.group = settings.CRAWL_CONSUMER_GROUP
        self.dead_letter_stream = settings.CRAWL_DEAD_LETTER_STREAM
        self.retention_seconds = settings.CRAWL_STREAM_RETENTION_SECONDS
        self.retention_after_id = settings.CRAWL_STREAM_RETENTION_AFTER_ID
        self.trim_cursor = self.retention_after_id
        self.retry_idle_ms = settings.CRAWL_RETRY_IDLE_MS
        self.max_deliveries = settings.CRAWL_MAX_DELIVERIES
        if self.retry_idle_ms < 1 or self.max_deliveries < 1:
            raise ValueError("CRAWL_RETRY_IDLE_MS and CRAWL_MAX_DELIVERIES must be positive")
        if self.dead_letter_stream == self.stream:
            raise ValueError("The crawl and dead-letter streams must be different")
        if self.retention_seconds < 0:
            raise ValueError("CRAWL_STREAM_RETENTION_SECONDS must be nonnegative")
        if self.retention_after_id and not re.fullmatch(r"[0-9]+-[0-9]+", self.retention_after_id):
            raise ValueError("CRAWL_STREAM_RETENTION_AFTER_ID must be a stream entry ID")
        self.consumer = f"django-{socket.gethostname()}-{os.getpid()}-{uuid4().hex[:8]}"
        self.claim_cursor = "0-0"

    def ensure_group(self):
        try:
            self.client.xgroup_create(self.stream, self.group, id="0", mkstream=True)
        except ResponseError as error:
            if "BUSYGROUP" not in str(error):
                raise

    def send_save_result(self, message_id, extra, result):
        if not isinstance(extra, dict) or not extra.get("request_save_result"):
            return
        key = save_result_key(message_id)
        with self.client.pipeline() as pipe:
            pipe.rpush(key, result)
            pipe.expire(key, 60)
            pipe.execute()

    def process_message(self, message_id, entry):
        close_old_connections()
        data, extra = {}, {}
        try:
            data = json.loads(entry["data"])
            extra = json.loads(entry["file_crawl_extra"])
            if not isinstance(extra, dict):
                raise ValueError("file_crawl_extra must be an object")
            if extra.get("crawl_status") == "failed":
                raise CriticalListingError("Crawler exhausted critical title/uid extraction")
            received_at = datetime.fromtimestamp(int(message_id.split("-")[0]) / 1000, datetime_timezone.utc)
            instance = save_to_postgres(data, extra["category"], extra, received_at=received_at)
        except Exception as error:
            self.send_save_result(message_id, extra, "failed")
            if isinstance(error, (OperationalError, InterfaceError, ProgrammingError)):
                # Outages must not send otherwise valid records to the failed stream.
                raise
            logger.exception("Failed to persist Redis message %s", message_id)
            pending = self.client.xpending_range(
                self.stream, self.group, message_id, message_id, 1
            )
            terminal = isinstance(extra, dict) and extra.get("crawl_status") == "failed"
            if pending and (terminal or pending[0]["times_delivered"] >= self.max_deliveries):
                moved = self.client.eval(
                    DEAD_LETTER_SCRIPT, 2, self.stream, self.dead_letter_stream,
                    self.group, message_id, self.consumer,
                    entry.get("data", ""), entry.get("file_crawl_extra", ""),
                    f"{type(error).__name__}: {error}"[:4000],
                    pending[0]["times_delivered"], timezone.now().isoformat(),
                )
                if moved:
                    logger.error("Archived failed message %s in %s", message_id, self.dead_letter_stream)
                    result = data if isinstance(data, dict) else {}
                    metadata = extra if isinstance(extra, dict) else {}
                    errors = message_list(metadata.get("file_errors"))
                    if not terminal or not errors:
                        errors.append(f"Failed to save: {type(error).__name__}: {error}")
                    card_logger.info(card_result_line(
                        result.get("uid"), result.get("url"), errors,
                        message_list(metadata.get("file_warns")), failed=True,
                    ))
            return
        finally:
            close_old_connections()

        # Acknowledge after commit. Stream retention accounts for other groups.
        self.send_save_result(message_id, extra, "created" if instance._crawl_event_created else "duplicate")
        if self.client.xack(self.stream, self.group, message_id):
            card_logger.info(card_result_line(
                instance.uid, instance.url,
                instance._crawl_event_errors, instance._crawl_event_warnings,
            ))
            logger.info("PostgreSQL committed uid=%s message_id=%s", instance.uid, message_id)

    def run_once(self, block=True):
        claimed = self.client.xautoclaim(
            self.stream, self.group, self.consumer, self.retry_idle_ms,
            self.claim_cursor, count=1,
        )
        self.claim_cursor, entries = claimed[:2]
        if len(claimed) > 2 and claimed[2]:
            logger.warning("Source entries deleted while pending: %s", claimed[2])
        processed = 0
        for message_id, entry in entries:
            if self.stop_event.is_set():
                return processed
            self.process_message(message_id, entry)
            processed += 1
        if self.stop_event.is_set():
            return processed
        kwargs = {"count": 1}
        if block and not processed:
            kwargs["block"] = 5000
        messages = self.client.xreadgroup(
            self.group, self.consumer, {self.stream: ">"}, **kwargs
        )
        for _, entries in messages:
            for message_id, entry in entries:
                if self.stop_event.is_set():
                    return processed
                self.process_message(message_id, entry)
                processed += 1
        return processed

    def trim_stream(self):
        cutoff_ms = int((time() - self.retention_seconds) * 1000)
        try:
            entries = self.client.xrange(
                self.stream, min=f"({self.trim_cursor}", max=f"({cutoff_ms}-0", count=STREAM_TRIM_BATCH,
            )
            deleted = []
            if entries:
                ids = [message_id for message_id, _ in entries]
                deleted = self.client.execute_command(
                    "XDELEX", self.stream, "ACKED", "IDS", len(ids), *ids,
                )
        except RedisError as error:
            if isinstance(error, ResponseError) and str(error).lower().startswith("unknown command 'xdelex'"):
                self.retention_seconds = 0
                logger.warning("Stream retention requires Redis 8.2 or newer stream=%s", self.stream)
            else:
                logger.warning("Stream retention failed stream=%s: %s", self.stream, error)
        else:
            # Revisit entries that were still pending or unread on this pass.
            self.trim_cursor = entries[-1][0] if len(entries) == STREAM_TRIM_BATCH else self.retention_after_id
            trimmed = deleted.count(1)
            if trimmed:
                logger.info("Trimmed acknowledged entries stream=%s count=%s", self.stream, trimmed)

    def run(self, once=False):
        delay = 1
        next_trim_at = 0
        try:
            while not self.stop_event.is_set():
                try:
                    self.ensure_group()
                    logger.info(
                        "Django Redis consumer started consumer=%s stream=%s group=%s",
                        self.consumer, self.stream, self.group,
                    )
                    while not self.stop_event.is_set():
                        processed = self.run_once(block=not once)
                        delay = 1
                        drained = once and not processed and self.claim_cursor == "0-0"
                        trim_due = drained if once else monotonic() >= next_trim_at
                        if self.retention_after_id and self.retention_seconds and trim_due:
                            self.trim_stream()
                            next_trim_at = monotonic() + 60
                        if drained:
                            return
                except (RedisError, OperationalError, InterfaceError, ProgrammingError):
                    logger.exception("Worker connection failed; retrying in %ss", delay)
                    connections.close_all()
                    if once:
                        raise
                    self.stop_event.wait(delay)
                    delay = min(delay * 2, 30)
        finally:
            connections.close_all()


def listen_redis(stop_event=None, once=False):
    RedisPostgresWorker(stop_event=stop_event).run(once=once)
