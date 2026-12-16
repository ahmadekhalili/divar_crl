"""Exercise crawl_files against local HTML without accessing Divar or Redis."""

from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from django.core.management import CommandError, call_command
from django.test import SimpleTestCase, override_settings
from playwright.sync_api import sync_playwright


@override_settings(CATEGORY="apartment", IS_EJARE=False, LOCATION_TO_SEARCH="کیانشهر",
                   LIMITED_MAX_FILES=False)
class CardDiscoveryTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        playwright = sync_playwright().start()
        cls.addClassCleanup(playwright.stop)
        cls.browser = playwright.chromium.launch(headless=True)
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.page = self.browser.new_page(service_workers="block")
        self.addCleanup(self.page.close)
        self.enterContext(patch("main.crawl.get_browser", return_value=(None, None, None, self.page)))
        self.enterContext(patch("main.management.commands.crawl_files.signal.signal"))
        self.enterContext(patch("main.card_discovery.MAP_WAIT_MS", 150))
        self.enterContext(patch("main.card_discovery.SCROLL_WAIT_MS", 400))
        self.queue = self.enterContext(patch("main.crawl.set_uid_url_redis", side_effect=len))

    def serve(self, html):
        def respond(route):
            self.query = parse_qs(urlsplit(route.request.url).query)
            route.fulfill(content_type="text/html; charset=utf-8", body="<!doctype html>" + html)

        self.page.route("**/*", respond)

    def test_nested_panel_retries_and_notices_new_ids_at_constant_height(self):
        self.serve("""
            <input class="browse-search-input__input-test" value="کیانشهر">
            <div id="panel" style="height:150px;overflow-y:auto">
                <article style="height:900px"><a href="/v/first?x=1">One</a></article>
            </div>
            <script>
                let hits = 0;
                const panel = document.getElementById('panel');
                panel.onscroll = () => {
                    if (panel.scrollTop !== 750) return;
                    if (++hits === 2) {
                        setTimeout(() => document.querySelector('a').href = '/v/second', 150);
                    }
                };
            </script>
        """)
        self.queue.side_effect = [0, 1]  # The first listing already exists in Redis.
        call_command("crawl_files")
        self.assertEqual(self.query["q"], ["کیانشهر"])
        self.assertEqual(self.query["has-photo"], ["true"])
        self.assertEqual([call.args[0] for call in self.queue.call_args_list], [
            [{"uid": "first", "url": "https://divar.ir/v/first", "mahale": "کیانشهر"}],
            [{"uid": "second", "url": "https://divar.ir/v/second", "mahale": "کیانشهر"}],
        ])

    @override_settings(LOCATION_TO_SEARCH=False)
    def test_document_scroll_waits_for_delayed_cards_and_skips_duplicate_links(self):
        self.serve("""
            <button onclick="this.remove()">× بستن نقشه</button>
            <article style="height:2000px">
                <a href="/v/first">One</a><a href="/v/first?tracking=2">One again</a>
            </article>
            <script>
                window.addEventListener('scroll', () => {
                    if (!document.querySelector('button')) {
                        setTimeout(() => document.querySelector('article').insertAdjacentHTML(
                            'beforeend', '<a href="/v/second">Two</a>'), 1100);
                    }
                }, {once: true});
            </script>
        """)
        call_command("crawl_files")
        self.assertNotIn("q", self.query)
        self.assertEqual([[card["uid"] for card in call.args[0]]
                          for call in self.queue.call_args_list], [["first"], ["second"]])

    @override_settings(LIMITED_MAX_FILES=True)
    def test_limited_mode_does_not_scroll(self):
        self.serve("""
            <input class="kt-nav-text-field__input" value="کیانشهر">
            <article><a href="/v/first">One</a></article>
        """)
        with patch("main.card_discovery._scroll_results") as scroll:
            call_command("crawl_files")
        scroll.assert_not_called()
        self.queue.assert_called_once()

    def test_unverified_search_fails_without_queuing_unfiltered_cards(self):
        self.serve("""
            <input class="kt-nav-text-field__input" value="">
            <article><a href="/v/wrong">Unfiltered</a></article>
        """)
        with patch("main.card_discovery.RESULTS_WAIT_MS", 200), self.assertLogs("web", "ERROR"), \
                self.assertRaisesMessage(CommandError, "Could not verify the search"):
            call_command("crawl_files")
        self.queue.assert_not_called()
        self.assertTrue(self.page.is_closed())

    def test_redirect_losing_query_fails_even_with_a_populated_search_box(self):
        self.serve("""
            <input class="kt-nav-text-field__input" value="کیانشهر">
            <article><a href="/v/wrong">Unfiltered</a></article>
            <script>history.replaceState(null, '', location.pathname)</script>
        """)
        with self.assertLogs("web", "ERROR"), self.assertRaisesMessage(CommandError, "lost the requested search"):
            call_command("crawl_files")
        self.queue.assert_not_called()
