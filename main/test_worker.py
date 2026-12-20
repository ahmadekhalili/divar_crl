import json
import os
import threading
import signal
import logging
import tempfile
from concurrent.futures import ThreadPoolExecutor
from io import StringIO
from decimal import Decimal
from unittest import skipUnless
from unittest.mock import patch
from uuid import uuid4

import redis
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import connection, connections
from django.db.utils import OperationalError, ProgrammingError
from django.test import SimpleTestCase, TestCase, TransactionTestCase, override_settings

from .models import Apartment, Vila, ZaminKolangy
from .redis_client import add_final_card_to_redis, wait_for_save_result
from .services.redis_consumer import RedisPostgresWorker, save_to_postgres
from .services.redis_consumer import card_logger
from .listing_integrity import CriticalListingError


def payload(**overrides):
    return {
        "uid": "example-123", "title": "Example listing", "is_ejare": False,
        "url": "https://example.com/example-123",
        "created_at": "2026-11-01T18:31:17+00:00",
        "metraj": "75", "age": "5", "otagh": "2", "zamin_metraj": "100",
        "total_price": "1000", "price_per_meter": "10",
        "rough_time": "yesterday", "rough_time_update": "today", "rough_address": "Area",
        "image_srcs": ["https://unreachable.invalid/photo.webp"],
        **overrides,
    }


class PersistenceTests(TestCase):
    def test_all_categories_preserve_nested_data_and_metadata(self):
        for category, model in (("apartment", Apartment), ("vila", Vila), ("zamin_kolangy", ZaminKolangy)):
            with self.subTest(category=category):
                save_to_postgres(payload(
                    map_tiles_buildings={"tile": [{"building_name": "School"}]},
                    agency=None, specs={"Kitchen": "Open"},
                ), category, {"file_errors": ["No address"], "file_warns": ["No phone"]})
                obj = model.objects.get(uid="example-123")
                self.assertEqual(obj.agency, "")
                self.assertEqual(obj.rough_time, "yesterday")
                self.assertEqual(obj.rough_time_update, "today")
                self.assertEqual(obj.rough_address, "Area")
                self.assertEqual(obj.map_tiles_buildings["tile"][0]["building_name"], "School")
                self.assertEqual(obj.crawl_errors, ["No address"])
                self.assertEqual(obj.crawl_warnings, ["No phone"])
                self.assertEqual(obj.image_srcs, ["https://unreachable.invalid/photo.webp"])

    def test_duplicate_and_old_deliveries_do_not_overwrite_new_data_or_manual_edits(self):
        obj = save_to_postgres(payload(), "apartment")
        created_at = obj.created_at
        obj.title = "Edited in admin"
        obj.image_paths = ["media/existing.webp"]
        obj.save()
        save_to_postgres(payload(), "apartment")
        save_to_postgres(payload(title="Old snapshot", created_at="2026-10-01T00:00:00Z"), "apartment")
        obj.refresh_from_db()
        self.assertEqual(obj.title, "Edited in admin")
        self.assertEqual(Apartment.objects.count(), 1)
        save_to_postgres(payload(title="New snapshot", created_at="2026-11-02T00:00:00Z"), "apartment")
        obj.refresh_from_db()
        self.assertEqual(obj.title, "New snapshot")
        self.assertEqual(obj.image_paths, ["media/existing.webp"])
        self.assertEqual(obj.created_at, created_at)

    def test_legacy_tracking_query_is_not_part_of_identity(self):
        obj = save_to_postgres(payload(uid="example-123?tracker_session_id=" + "x" * 100), "apartment")
        self.assertEqual(obj.uid, "example-123")

    def test_model_constraints_are_checked_before_persistence(self):
        with self.assertRaises(CriticalListingError):
            save_to_postgres(payload(uid="x" * 65), "apartment")
        self.assertEqual(Apartment.objects.count(), 0)

    def test_only_title_and_uid_are_required_and_bad_optional_values_are_preserved(self):
        original = payload(phone="bad-phone", metraj="x" * 100, image_srcs="bad-list", custom_field={"unknown": 42})
        obj = save_to_postgres(original, "apartment")
        self.assertEqual(obj.uid, "example-123")
        self.assertEqual(obj.title, "Example listing")
        self.assertIsNone(obj.phone)
        self.assertEqual(obj.raw_data, original)
        self.assertTrue(any("phone:" in error for error in obj.crawl_errors))
        self.assertTrue(any("metraj:" in error for error in obj.crawl_errors))
        self.assertTrue(any("image_srcs:" in error for error in obj.crawl_errors))

    def test_missing_noncritical_fields_do_not_prevent_saving(self):
        obj = save_to_postgres({"uid": "required123", "title": "Only required values"}, "vila")
        self.assertEqual(obj.url, "https://divar.ir/v/required123")
        self.assertTrue(any("is_ejare:" in error for error in obj.crawl_errors))

    def test_missing_title_or_identity_cannot_be_saved(self):
        for data in (payload(title=" \u200b "), payload(uid="", url="")):
            with self.subTest(data=data), self.assertRaises(CriticalListingError):
                save_to_postgres(data, "apartment")
        self.assertEqual(Apartment.objects.count(), 0)

    def test_uid_is_recovered_from_the_actual_listing_url(self):
        obj = save_to_postgres(payload(uid="", url="https://divar.ir/v/example-123?tracker_session_id=bad"), "apartment")
        self.assertEqual(obj.uid, "example-123")
        self.assertEqual(obj.url, "https://divar.ir/v/example-123")


class WorkerRecoveryTests(SimpleTestCase):
    def test_command_stops_gracefully_and_restores_signal_handlers(self):
        previous = signal.getsignal(signal.SIGTERM)

        def run_worker(**kwargs):
            self.assertTrue(kwargs["once"])
            signal.raise_signal(signal.SIGTERM)
            self.assertTrue(kwargs["stop_event"].is_set())

        with patch("main.management.commands.listen_redis.listen_redis", side_effect=run_worker):
            call_command("listen_redis", once=True, stdout=StringIO())
        self.assertEqual(signal.getsignal(signal.SIGTERM), previous)

    def test_connection_failure_backs_off_and_can_stop(self):
        event = threading.Event()
        worker = RedisPostgresWorker(stop_event=event)
        with patch.object(worker, "ensure_group", side_effect=redis.ConnectionError("offline")), \
                patch.object(event, "wait", side_effect=lambda delay: event.set()) as wait:
            worker.run()
        wait.assert_called_once_with(1)


@skipUnless(os.environ.get("CRAWL_TEST_REDIS_URL"), "Set CRAWL_TEST_REDIS_URL to an isolated Redis")
class RedisPersistenceTests(TransactionTestCase):
    def setUp(self):
        prefix = f"test:crawl:{uuid4().hex}"
        self.stream = prefix + ":data"
        self.failed = prefix + ":failed"
        self.client = redis.Redis.from_url(
            os.environ["CRAWL_TEST_REDIS_URL"], decode_responses=True,
            socket_connect_timeout=5, socket_timeout=10,
        )
        self.config = override_settings(
            CRAWL_STREAM=self.stream, CRAWL_CONSUMER_GROUP="test-group",
            CRAWL_DEAD_LETTER_STREAM=self.failed, CRAWL_RETRY_IDLE_MS=60000,
            CRAWL_MAX_DELIVERIES=2,
        )
        self.config.enable()
        self.addCleanup(self.config.disable)
        self.addCleanup(self.client.close)
        self.addCleanup(lambda: self.client.delete(self.stream, self.failed))
        self.worker = RedisPostgresWorker(client=self.client)
        self.worker.ensure_group()

    def publish(self, data=None, extra=None):
        with patch("main.redis_client.REDIS", self.client):
            return add_final_card_to_redis(
                data if data is not None else payload(),
                extra if extra is not None else {"category": "apartment", "file_errors": []},
            )

    def make_pending_stale(self, message_id, consumer=None):
        self.client.xclaim(
            self.stream, self.worker.group, consumer or self.worker.consumer,
            min_idle_time=0, message_ids=[message_id], idle=60001, justid=True,
        )

    @override_settings(DEBUG=False)
    def test_end_to_end_commits_then_acknowledges_without_deleting_source(self):
        message_id = self.publish()
        self.client.xgroup_create(self.stream, "other-group", id="0")
        self.worker.run(once=True)
        row = Apartment.objects.get(uid="example-123")
        self.assertEqual((row.rough_time, row.rough_time_update, row.rough_address),
                         ("yesterday", "today", "Area"))
        self.assertEqual(self.client.xpending(self.stream, self.worker.group)["pending"], 0)
        self.assertEqual(self.client.xrange(self.stream)[0][0], message_id)
        other = self.client.xreadgroup("other-group", "other", {self.stream: ">"})
        self.assertEqual(other[0][1][0][0], message_id)

    @override_settings(CRAWL_STREAM_RETENTION_AFTER_ID="1000-0", CRAWL_STREAM_RETENTION_SECONDS=10)
    def test_retention_preserves_existing_recent_pending_and_unread_entries(self):
        worker = RedisPostgresWorker(client=self.client)
        ids = protected, eligible, pending, unread, recent = (
            "1000-0", "2000-0", "3000-0", "4000-0", "95000-0",
        )
        for message_id in ids:
            self.client.xadd(self.stream, {"data": "test"}, id=message_id)
        self.client.xgroup_create(self.stream, "other-group", id="0")
        self.client.xreadgroup(worker.group, worker.consumer, {self.stream: ">"})
        self.client.xack(self.stream, worker.group, *ids)
        self.client.xreadgroup("other-group", "other", {self.stream: ">"}, count=3)
        self.client.xack(self.stream, "other-group", protected, eligible)

        with patch("main.services.redis_consumer.time", return_value=100):
            worker.run(once=True)

        self.assertEqual([message_id for message_id, _ in self.client.xrange(self.stream)],
                         [protected, pending, unread, recent])
        self.assertEqual(self.client.xpending(self.stream, "other-group")["pending"], 1)

    def test_formatted_prices_cross_redis_and_are_saved_as_exact_decimals(self):
        original = payload(total_price="\u200f۹,۳۰۰,۰۰۰,۰۰۰ تومان", price_per_meter="١٦٩٬٠٩٠٬٠٠٠ تومان")
        self.publish(original)
        with patch.object(card_logger, "info") as log:
            self.worker.run(once=True)
        row = Apartment.objects.get(uid="example-123")
        self.assertEqual(row.total_price, Decimal("9300000000.00"))
        self.assertEqual(row.price_per_meter, Decimal("169090000.00"))
        self.assertIsInstance(row.total_price, Decimal)
        self.assertEqual(row.raw_data["total_price"], original["total_price"])
        self.assertEqual(self.client.xpending(self.stream, self.worker.group)["pending"], 0)
        log.assert_called_once()

    @override_settings(CARD_CRAWLER_PENDDINGS=1)
    def test_save_results_are_per_message_and_duplicates_still_update(self):
        extra = {"category": "apartment", "request_save_result": True}
        first = self.publish(extra=extra)
        newer = self.publish(payload(title="Updated", created_at="2026-11-02T00:00:00Z"), extra)
        invalid = self.publish(payload(title=""), extra)
        self.worker.run(once=True)
        with patch("main.redis_client.REDIS", self.client):
            self.assertEqual(wait_for_save_result(newer), "duplicate")
            self.assertEqual(wait_for_save_result(first), "created")
            self.assertEqual(wait_for_save_result(invalid), "failed")
        self.assertEqual(Apartment.objects.get().title, "Updated")

    def test_cards_file_has_one_line_in_the_old_format_even_if_message_is_reprocessed(self):
        message_id = self.publish()
        entries = self.client.xreadgroup(self.worker.group, self.worker.consumer, {self.stream: ">"})
        entry = entries[0][1][0][1]
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "cards.log")
            handler = logging.FileHandler(path, encoding="utf-8")
            handler.setFormatter(logging.Formatter("%(asctime)s - %(message)s"))
            try:
                with patch.object(card_logger, "handlers", [handler]):
                    self.worker.process_message(message_id, entry)
                    self.worker.process_message(message_id, entry)
            finally:
                handler.close()
            with open(path, encoding="utf-8") as log:
                lines = log.read().splitlines()
        self.assertEqual(len(lines), 1)
        self.assertRegex(lines[0], r"^\d{4}-\d{2}-\d{2} .* - ✅ - \(uid=example-123, url=https://example.com/example-123\)  errors: \[\]  warns: \[\]$")

    def test_failed_critical_crawl_logs_one_final_failure_and_stores_no_incomplete_listing(self):
        self.publish(payload(title=""), {"category": "apartment", "crawl_status": "failed",
                                        "file_errors": ["Title unavailable"], "file_warns": []})
        with patch.object(card_logger, "info") as log:
            self.worker.run(once=True)
        self.assertEqual(Apartment.objects.count(), 0)
        self.assertEqual(self.client.xlen(self.failed), 1)
        log.assert_called_once_with("❌ - (uid=example-123, url=https://example.com/example-123)  errors: ['Title unavailable']  warns: []")

    def test_restart_recovers_abandoned_pending_message(self):
        message_id = self.publish()
        self.client.xreadgroup(self.worker.group, "dead-consumer", {self.stream: ">"})
        self.make_pending_stale(message_id, consumer="dead-consumer")
        self.worker.run(once=True)
        self.assertEqual(Apartment.objects.get().uid, "example-123")
        self.assertEqual(self.client.xpending(self.stream, self.worker.group)["pending"], 0)

    def test_poison_message_is_archived_after_retries_and_does_not_block_good_message(self):
        message_id = self.publish(extra={"category": "unsupported"})
        original = self.client.xrange(self.stream)[0][1]
        with patch.object(card_logger, "info") as log:
            self.worker.run_once(block=False)
        log.assert_not_called()
        self.assertEqual(self.client.xpending(self.stream, self.worker.group)["pending"], 1)
        self.make_pending_stale(message_id)
        self.publish(payload(uid="good"))
        self.worker.run(once=True)
        failed = self.client.xrange(self.failed)[0][1]
        self.assertEqual(failed["source_id"], message_id)
        self.assertEqual(failed["data"], original["data"])
        self.assertEqual(failed["deliveries"], "2")
        self.assertTrue(Apartment.objects.filter(uid="good").exists())
        self.assertEqual(self.client.xpending(self.stream, self.worker.group)["pending"], 0)
        self.assertEqual(self.client.xlen(self.stream), 2)

    @override_settings(CRAWL_MAX_DELIVERIES=1)
    def test_failed_archive_does_not_acknowledge_or_drop_the_message(self):
        self.worker.max_deliveries = 1
        self.publish(extra={"category": "unsupported"})
        self.client.set(self.failed, "wrong-type")
        with self.assertRaises(redis.ResponseError):
            self.worker.run_once(block=False)
        self.assertEqual(self.client.xpending(self.stream, self.worker.group)["pending"], 1)
        self.assertEqual(self.client.xlen(self.stream), 1)

    def test_acknowledgement_failure_replays_without_duplicates(self):
        message_id = self.publish()
        with patch.object(self.client, "xack", side_effect=redis.ConnectionError("lost ack")):
            with self.assertRaises(redis.ConnectionError):
                self.worker.run_once(block=False)
        self.assertEqual(Apartment.objects.count(), 1)
        self.make_pending_stale(message_id)
        restarted = RedisPostgresWorker(client=self.client)
        restarted.run(once=True)
        self.assertEqual(Apartment.objects.count(), 1)
        self.assertEqual(self.client.xpending(self.stream, self.worker.group)["pending"], 0)

    @override_settings(CARD_CRAWLER_PENDDINGS=1)
    def test_postgres_outage_keeps_message_pending_even_at_retry_limit(self):
        self.worker.max_deliveries = 1
        message_id = self.publish(extra={"category": "apartment", "request_save_result": True})
        with patch("main.services.redis_consumer.save_to_postgres", side_effect=OperationalError("offline")):
            with self.assertRaises(OperationalError):
                self.worker.run_once(block=False)
        with patch("main.redis_client.REDIS", self.client):
            self.assertEqual(wait_for_save_result(message_id), "failed")
        self.assertEqual(self.client.xpending(self.stream, self.worker.group)["pending"], 1)
        self.assertEqual(self.client.xlen(self.failed), 0)

    def test_missing_migration_keeps_valid_message_pending(self):
        self.worker.max_deliveries = 1
        self.publish()
        with patch("main.services.redis_consumer.save_to_postgres", side_effect=ProgrammingError("missing column")):
            with self.assertRaises(ProgrammingError):
                self.worker.run_once(block=False)
        self.assertEqual(self.client.xpending(self.stream, self.worker.group)["pending"], 1)
        self.assertEqual(self.client.xlen(self.failed), 0)

    def test_concurrent_snapshots_keep_one_row_with_the_newest_data(self):
        if connection.vendor != "postgresql":
            self.skipTest("Requires PostgreSQL row locks")
        barrier = threading.Barrier(2)

        def save(snapshot):
            try:
                barrier.wait(timeout=5)
                return save_to_postgres(snapshot, "apartment").uid
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as executor:
            old = executor.submit(save, payload(title="Old", created_at="2026-11-01T00:00:00Z"))
            new = executor.submit(save, payload(title="New", created_at="2026-11-02T00:00:00Z"))
            self.assertEqual(old.result(timeout=10), "example-123")
            self.assertEqual(new.result(timeout=10), "example-123")
        self.assertEqual(Apartment.objects.count(), 1)
        self.assertEqual(Apartment.objects.get().title, "New")

    def test_once_scans_past_recent_pending_entries_to_recover_older_work(self):
        for index in range(11):
            self.publish(payload(uid=f"item-{index}"))
        messages = self.client.xreadgroup(self.worker.group, "dead", {self.stream: ">"}, count=11)
        self.make_pending_stale(messages[0][1][-1][0], consumer="dead")
        self.worker.run(once=True)
        self.assertQuerySetEqual(Apartment.objects.values_list("uid", flat=True), ["item-10"])
        self.assertEqual(self.client.xpending(self.stream, self.worker.group)["pending"], 10)
