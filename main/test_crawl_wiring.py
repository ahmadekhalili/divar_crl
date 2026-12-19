"""Run with the full crawler environment, rather than the minimal worker image."""

import os
from unittest.mock import Mock, patch

from django.test import SimpleTestCase, override_settings
from django.core.management import call_command, CommandError
from django.conf import settings
from playwright.sync_api import sync_playwright

from .crawl import Apartment, GetElement, GetValue, Vila, ZaminKolangy, crawl_file_batch, crawl_files
from .redis_client import get_uid_url_redis
from .schemas import VilaItem


class CrawlerWiringTests(SimpleTestCase):
    def setUp(self):
        environment = patch.dict(os.environ, {"screenshot_map_path": "media/file_{uid}/file_mapes"})
        environment.start()
        self.addCleanup(environment.stop)

    def test_listing_info_row_open_and_collapsed(self):
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            page = browser.new_page()
            page.set_content("""
                <button class="kt-info-row" aria-expanded="true">
                    <p class="kt-info-row__title">اطلاعات بیشتر</p>
                    <p class="kt-description-row__text">انتشار آگهی: اشتباه</p>
                </button>
                <button class="kt-info-row kt-info-row--open kt-info-row--has-content"
                        aria-expanded="true" onclick="this.remove()">
                    <p class="kt-info-row__title">۲ ساعت پیش در پرند، فاز ۶، خ جهاد</p>
                    <div class="kt-info-row__content">
                        <p class="kt-description-row__text">انتشار آگهی: ۲۲ آذر ۱۴۰۵، ۱۷:۱۱
آخرین به‌روز‌رسانی: ۲۲ آذر ۱۴۰۵، ۱۷:۱۱</p>
                    </div>
                </button>
            """)
            for category in (Apartment, Vila, ZaminKolangy):
                with self.subTest(category=category):
                    card = category(uid="Ab12_-34", is_ejare=False)
                    card.crawl_time_and_address(GetElement(page, card))
                    data = card.file.model_dump(mode="json")
                    self.assertEqual(data["rough_address"], "پرند، فاز ۶، خ جهاد")
                    self.assertEqual(data["rough_time"], "۲۲ آذر ۱۴۰۵، ۱۷:۱۱")
                    self.assertEqual(data["rough_time_update"], "۲۲ آذر ۱۴۰۵، ۱۷:۱۱")

            page.set_content("""
                <button class="kt-info-row" aria-expanded="false"
                        onclick="this.setAttribute('aria-expanded', 'true');
                                 this.append(document.querySelector('template').content.cloneNode(true))">
                    <p class="kt-info-row__title">دیروز در تهران، هروی</p>
                </button>
                <template><p class="kt-description-row__text">آخرین نردبان: ۱۲:۰۰
آخرین به روز رسانی: ۲۲ آذر، ۱۰:۰۰
انتشار آگهی: ۲۱ آذر، ۰۹:۱۵</p></template>
            """)
            self.assertEqual(GetElement(page).get_time_and_address(),
                             ("۲۱ آذر، ۰۹:۱۵", "۲۲ آذر، ۱۰:۰۰", "تهران، هروی"))
            browser.close()

    def test_missing_update_is_not_substituted_with_another_time(self):
        self.assertEqual(GetElement.parse_listing_times("آخرین نردبان: ۱۲:۰۰\nانتشار آگهی: ۱۰:۱۵"),
                         ("۱۰:۱۵", ""))

    def test_actual_cardbox_uid_parser_excludes_tracking_parameters(self):
        ok, uid = GetElement(Mock()).get_uid("/v/listing/Ab12_-34?tracker_session_id=wrong")
        self.assertTrue(ok)
        self.assertEqual(uid, "Ab12_-34")

    def test_vila_uses_its_own_schema_instead_of_mutating_apartment_fields(self):
        card = Vila(uid="Ab12_-34", is_ejare=False)
        self.assertIsInstance(card.file, VilaItem)
        self.assertEqual(card.file.zamin_metraj, "")

    def test_missing_price_rows_use_the_requested_category_fields(self):
        card = Vila(uid="Ab12_-34", is_ejare=False)
        card.file.zamin_metraj = "100"
        card.file.total_price = "2000"
        card.file.price_per_meter = "20"
        page = Mock()
        page.locator.return_value.all.return_value = []
        result = GetValue(page, file_crawl=card).get_tprice_pprice_floor("zamin_metraj", "total_price", "price_per_meter")
        self.assertEqual(result, ("100", "2000", "20"))
        self.assertEqual(len(card.file_errors), 1)

    def test_recovered_title_is_not_flagged_as_failed_by_finally(self):
        card = Apartment(uid="Ab12_-34", is_ejare=False)
        card.file.url = "https://divar.ir/v/Ab12_-34"
        with patch("main.crawl.prepare_listing_page", return_value=("Recovered", ["Title recovered after 2 page attempts"])):
            title = GetValue(Mock(), file_crawl=card).get_title_of_file()
        self.assertEqual(title, "Recovered")
        self.assertEqual(card.file_errors, [])
        self.assertEqual(card.file_warns, ["Title recovered after 2 page attempts"])

    @override_settings(LOCATION_TO_SEARCH=False)
    def test_empty_input_queue_returns_a_clean_sentinel(self):
        with patch("main.redis_client.REDIS.blpop", return_value=None):
            self.assertEqual(get_uid_url_redis(mahale=settings.LOCATION_TO_SEARCH), (None, None, ""))

    @override_settings(MAX_FILE_CRAWL=None, LOCATION_TO_SEARCH="Area")
    def test_crawler_never_emits_a_second_card_summary_after_publication(self):
        with patch("main.crawl.get_uid_url_redis", return_value=("Ab12_-34", "/v/Ab12_-34", "Area")) as get_card, \
                patch("main.crawl.crawl_and_publish", return_value=(True, {"file_errors": []})), \
                patch("main.crawl.wait_for_save_result") as wait, \
                self.assertNoLogs("cards", level="INFO"):
            complete, errors = crawl_file_batch(Mock(), batch_size=1)
        get_card.assert_called_once_with(mahale="Area")
        wait.assert_not_called()
        self.assertTrue(complete)
        self.assertEqual(errors, [])

    @override_settings(MAX_FILE_CRAWL=1)
    def test_only_duplicate_uids_leave_quota_unchanged(self):
        for outcome in ("created", "failed"):
            with self.subTest(outcome=outcome), \
                    patch("main.crawl.get_uid_url_redis", side_effect=[
                        ("old", "/v/old", ""), ("next", "/v/next", ""),
                    ]), \
                    patch("main.crawl.crawl_and_publish", side_effect=[
                        (True, {"message_id": "1-0"}), (True, {"message_id": "2-0"}),
                    ]), \
                    patch("main.crawl.wait_for_save_result", side_effect=["duplicate", outcome]) as wait, \
                    patch("main.crawl.PkayWrightStealth"), patch("main.crawl.close_playwright"):
                self.assertEqual(crawl_files(), (True, []))
                self.assertEqual([call.args[0] for call in wait.call_args_list], ["1-0", "2-0"])

    @override_settings(MAX_FILE_CRAWL=1)
    def test_worker_timeout_is_not_reported_as_success(self):
        with patch("main.crawl.get_uid_url_redis", return_value=("uid", "/v/uid", "")), \
                patch("main.crawl.crawl_and_publish", return_value=(True, {"message_id": "1-0"})), \
                patch("main.redis_client.REDIS.blpop", return_value=None):
            complete, errors = crawl_file_batch(Mock(), batch_size=1)
        self.assertFalse(complete)
        self.assertIn("No PostgreSQL worker response", errors[0])

    @override_settings(MAX_FILE_CRAWL=51)
    def test_browser_remains_open_across_batches(self):
        driver = Mock()
        closed, sizes = [], []

        def next_page():
            self.assertFalse(closed, "Browser was closed before the next batch")
            return driver.page

        def batch(page, size):
            sizes.append(size)
            return True, []

        driver.get_new_page.side_effect = next_page
        with patch("main.crawl.PkayWrightStealth", return_value=driver), \
                patch("main.crawl.crawl_file_batch", side_effect=batch), \
                patch("main.crawl.close_playwright", side_effect=lambda *args: closed.append(True)):
            complete, errors = crawl_files()
        self.assertTrue(complete)
        self.assertEqual(sizes, [50, 1])
        self.assertEqual(closed, [True])

    @override_settings(MAX_FILE_CRAWL=None)
    def test_unlimited_crawl_stops_cleanly_when_the_queue_is_empty(self):
        with patch("main.crawl.PkayWrightStealth"), \
                patch("main.crawl.crawl_file_batch", return_value=(False, [])), \
                patch("main.crawl.close_playwright"):
            self.assertEqual(crawl_files(), (True, []))

    @override_settings(MAX_FILE_CRAWL=1)
    def test_publication_failure_is_not_reported_as_success(self):
        with patch("main.crawl.PkayWrightStealth"), \
                patch("main.crawl.crawl_file_batch", return_value=(False, ["Redis unavailable"])), \
                patch("main.crawl.close_playwright"):
            self.assertEqual(crawl_files(), (False, ["Redis unavailable"]))

    def test_crawl_command_returns_an_error_when_publication_fails(self):
        with patch("main.management.commands.crawl.crawl_files", return_value=(False, ["Redis unavailable"])), \
                patch("main.management.commands.crawl.signal.signal"), \
                self.assertRaisesMessage(CommandError, "Redis unavailable"):
            call_command("crawl")
