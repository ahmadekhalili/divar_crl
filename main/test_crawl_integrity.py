"""Deterministic extraction regressions; browser tests never contact Divar."""

import importlib.util
import unittest
from unittest.mock import Mock

from .card_logging import card_result_line
from .crawl_pipeline import crawl_and_publish
from .listing_integrity import (
    CriticalListingError, ListingUnavailable, listing_identity,
    prepare_listing_page, required_listing_data,
)


class ListingIdentityTests(unittest.TestCase):
    def test_tracking_query_and_fragment_are_not_identity(self):
        self.assertEqual(
            listing_identity("", "/v/a-listing/Ab12_-34/?tracker_session_id=wrong#section"),
            ("Ab12_-34", "https://divar.ir/v/a-listing/Ab12_-34"),
        )

    def test_disagreeing_identity_is_not_silently_reassigned(self):
        with self.assertRaises(CriticalListingError):
            listing_identity("original", "https://divar.ir/v/different")

    def test_missing_url_is_reconstructed_without_inventing_a_uid(self):
        result = required_listing_data({"uid": "Ab12_-34", "title": "  Listing\n title "})
        self.assertEqual(result["uid"], "Ab12_-34")
        self.assertEqual(result["title"], "Listing title")
        self.assertEqual(result["url"], "https://divar.ir/v/Ab12_-34")

    def test_bad_hosts_and_non_post_paths_are_rejected(self):
        for url in ("https://evil.example/v/token", "https://divar.ir/s/tehran", "Could not find URL"):
            with self.subTest(url=url), self.assertRaises(CriticalListingError):
                listing_identity("", url)

    def test_old_log_format_has_no_progress_or_message_id_fields(self):
        self.assertEqual(card_result_line("u", "url", [], []), "✅ - (uid=u, url=url)  errors: []  warns: []")
        self.assertEqual(card_result_line("u", "url", [], ["retry"]), "✅⚠️ - (uid=u, url=url)  errors: []  warns: ['retry']")
        self.assertEqual(card_result_line("u", "url", ["map"], []), "❌ - (uid=u, url=url)  errors: ['map']  warns: []")
        self.assertEqual(len(card_result_line("u\n", "url\n", ["bad\nvalue"], []).splitlines()), 1)


@unittest.skipUnless(importlib.util.find_spec("playwright"), "Playwright is required for browser regressions")
class BrowserListingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from playwright.sync_api import sync_playwright
        cls.playwright = sync_playwright().start()
        try:
            cls.browser = cls.playwright.chromium.launch(headless=True)
        except Exception:
            cls.playwright.stop()
            raise

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()

    def setUp(self):
        self.context = self.browser.new_context(service_workers="block")
        self.page = self.context.new_page()
        self.url = "https://divar.ir/v/test-listing/Ab12_-34"
        self.addCleanup(self.context.close)

    def serve(self, html, status=200):
        self.page.route("**/*", lambda route: route.fulfill(status=status, content_type="text/html; charset=utf-8", body=html))

    def prepare(self, **kwargs):
        return prepare_listing_page(self.page, "Ab12_-34", self.url, timeout_ms=300, backoff_ms=0, **kwargs)

    def test_waits_for_nonempty_hydrated_title(self):
        self.serve('''<h1 class="kt-page-title__title"> </h1>
            <script>setTimeout(() => document.querySelector('h1').textContent = 'Hydrated title', 60)</script>''')
        title, warnings = self.prepare(attempts=1)
        self.assertEqual(title, "Hydrated title")
        self.assertEqual(warnings, [])

    def test_changed_heading_class_and_metadata_fallbacks(self):
        for html, expected, warning in (
            ('<main><h1 class="new-title-class">Alternate title</h1></main>', "Alternate title", None),
            ('<meta property="og:title" content="Metadata title | دیوار"><meta property="og:url" content="https://divar.ir/v/Ab12_-34">', "Metadata title", "og:title"),
            ('<script type="application/ld+json">{"@type":"RealEstateListing","name":"Structured title","url":"https://divar.ir/v/Ab12_-34"}</script>', "Structured title", "json-ld"),
        ):
            with self.subTest(expected=expected):
                self.page.unroute_all()
                self.serve(html)
                title, warnings = self.prepare(attempts=1)
                self.assertEqual(title, expected)
                if warning:
                    self.assertIn(warning, warnings[0])

    def test_success_on_last_retry_is_not_marked_as_failed(self):
        hits = []

        def route_page(route):
            hits.append(1)
            html = "<h1></h1>" if len(hits) == 1 else '<h1 class="kt-page-title__title">Recovered title</h1>'
            route.fulfill(content_type="text/html; charset=utf-8", body=html)

        self.page.route("**/*", route_page)
        title, warnings = self.prepare(attempts=2)
        self.assertEqual(title, "Recovered title")
        self.assertEqual(len(hits), 2)
        self.assertIn("2 page attempts", warnings[-1])

    def test_deleted_page_cannot_scrape_recommended_cards(self):
        self.serve('''<p>این صفحه حذف شده یا وجود ندارد</p>
            <h1 class="kt-page-title__title">Unrelated recommended listing</h1>
            <meta property="og:title" content="Cached title">''')
        with self.assertRaises(ListingUnavailable):
            self.prepare(attempts=3)

    def test_http_not_found_is_terminal(self):
        self.serve('<h1 class="kt-page-title__title">Unrelated recommendation</h1>', status=404)
        with self.assertRaises(ListingUnavailable):
            self.prepare(attempts=3)

    def test_wrong_listing_redirect_is_rejected(self):
        def redirect(route):
            if route.request.url == self.url:
                route.fulfill(status=302, headers={"location": "https://divar.ir/v/Other123"})
            else:
                route.fulfill(content_type="text/html; charset=utf-8", body='<h1 class="kt-page-title__title">Wrong listing</h1>')

        self.page.route("**/*", redirect)
        with self.assertRaises(CriticalListingError):
            self.prepare(attempts=1)

    def test_metadata_for_another_listing_is_not_a_title_fallback(self):
        self.serve('''<meta property="og:title" content="Unrelated title">
            <meta property="og:url" content="https://divar.ir/v/Wrong123">
            <script type="application/ld+json">{"@type":"Product","name":"Wrong product","url":"https://divar.ir/v/Wrong123"}</script>''')
        with self.assertRaises(CriticalListingError):
            self.prepare(attempts=1)

    def test_persian_joiners_inside_the_title_are_preserved(self):
        self.serve('<h1 class="kt-page-title__title">آپارتمان\u200cهای نوساز</h1>')
        title, warnings = self.prepare(attempts=1)
        self.assertEqual(title, "آپارتمان\u200cهای نوساز")

    def test_optional_extraction_failure_still_publishes_verified_core_once(self):
        from .schemas import ApartmentItem
        self.serve('<h1 class="kt-page-title__title">Verified title</h1>')

        class Card:
            def __init__(self, uid, is_ejare):
                self.file = ApartmentItem(uid=uid, is_ejare=is_ejare, url="")
                self.file_errors, self.file_warns = [], []

            def run(self, page):
                self.file.title = ""
                self.file.uid = ""
                self.file.metraj = "75"
                raise RuntimeError("Map unavailable")

        publish = Mock()
        complete, result = crawl_and_publish(
            self.page, uid="", url=self.url + "?tracker_session_id=old", mahale="Area",
            category="apartment", is_ejare=False, factory=Card, publish=publish,
            attempts=1, timeout_ms=300,
        )
        self.assertTrue(complete)
        publish.assert_called_once()
        data, extra = publish.call_args.args
        self.assertEqual(data["title"], "Verified title")
        self.assertEqual(data["uid"], "Ab12_-34")
        self.assertEqual(data["metraj"], "75")
        self.assertIn("Map unavailable", extra["file_errors"][0])
        self.assertEqual(extra["crawl_status"], "complete")

    def test_missing_title_publishes_one_failure_without_running_optional_extraction(self):
        self.serve("<h1> </h1><meta property='og:title' content='دیوار'>")
        publish, factory = Mock(), Mock()
        complete, extra = crawl_and_publish(
            self.page, uid="Ab12_-34", url=self.url, mahale="Area", category="apartment",
            is_ejare=False, factory=factory, publish=publish, attempts=1, timeout_ms=150,
        )
        self.assertFalse(complete)
        factory.assert_not_called()
        publish.assert_called_once()
        self.assertEqual(extra["crawl_status"], "failed")

    def test_optional_serialization_failure_cannot_discard_verified_title_uid(self):
        self.serve('<h1 class="kt-page-title__title">Verified title</h1>')

        class Draft:
            def __init__(self):
                self.metraj = "88"

            def model_dump(self, **kwargs):
                raise ValueError("Bad optional serializer")

        class Card:
            def __init__(self, **kwargs):
                self.file = Draft()
                self.file_errors, self.file_warns = [], []

            def run(self, page):
                pass

        publish = Mock()
        complete, extra = crawl_and_publish(
            self.page, uid="Ab12_-34", url=self.url, mahale="Area", category="apartment",
            is_ejare=False, factory=Card, publish=publish, attempts=1, timeout_ms=300,
        )
        self.assertTrue(complete)
        data = publish.call_args.args[0]
        self.assertEqual((data["uid"], data["title"], data["metraj"]), ("Ab12_-34", "Verified title", "88"))
        self.assertIn("Optional serialization error", extra["file_errors"][0])


if __name__ == "__main__":
    unittest.main()
