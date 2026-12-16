"""Discover Divar listing URLs without depending on the page's scroll height."""

import logging
import time
from urllib.parse import parse_qs, urlencode, urlsplit

from playwright.sync_api import TimeoutError as PlaywrightTimeout

from .listing_integrity import listing_identity


logger = logging.getLogger("web")
CARD_LINKS = ':is(article, .kt-post-card, .unsafe-kt-post-card) a[href*="/v/"]'
SEARCH_INPUT = 'input.kt-nav-text-field__input, input[class*="browse-search-input"]'
MAP_WAIT_MS = 3000
RESULTS_WAIT_MS = 10000
SCROLL_WAIT_MS = 3000
MAX_IDLE_SCROLLS = 3


def _open_results(page, url, location):
    # Navigate directly to the query so there is no previous, unfiltered batch
    # still on screen while the client switches searches.
    if location:
        url += ("&" if urlsplit(url).query else "?") + urlencode({"q": location})
    response = page.goto(url)
    if response and not response.ok:
        raise RuntimeError(f"Listing search returned HTTP {response.status}")

    close = page.get_by_role("button", name="بستن نقشه").first
    try:
        close.wait_for(state="visible", timeout=MAP_WAIT_MS)
    except PlaywrightTimeout:
        logger.debug("No map close button. Checking the listing panel.")
    else:
        close.click(timeout=5000)
        close.wait_for(state="hidden", timeout=5000)
        logger.info("Map closed.")

    if location:
        try:
            page.wait_for_function(
                """([selector, query]) => Array.from(document.querySelectorAll(selector))
                    .some(input => input.value.trim() === query)""",
                arg=[SEARCH_INPUT, location], timeout=RESULTS_WAIT_MS,
            )
        except PlaywrightTimeout as error:
            raise RuntimeError(f"Could not verify the search for {location!r}") from error
    page.locator(CARD_LINKS).first.wait_for(state="attached", timeout=RESULTS_WAIT_MS)


def _new_cards(page, location, seen):
    # Snapshot all links together. Divar recycles card elements as we scroll.
    hrefs = page.locator(CARD_LINKS).evaluate_all("links => links.map(a => a.href)")
    if location and parse_qs(urlsplit(page.url).query).get("q") != [location]:
        raise RuntimeError(f"Results page lost the requested search for {location!r}")
    cards = []
    for href in hrefs:
        try:
            uid, url = listing_identity("", href)
        except ValueError:
            continue
        if uid not in seen:
            seen.add(uid)
            cards.append({"uid": uid, "url": url, "mahale": location})
    return cards


def _scroll_results(page):
    # The map layout scrolls inside a panel even when the window cannot move.
    return page.locator(CARD_LINKS).last.evaluate(
        """async link => {
            let target = link.parentElement;
            while (target && target !== document.scrollingElement) {
                if (/(auto|scroll)/.test(getComputedStyle(target).overflowY)
                    && target.scrollHeight > target.clientHeight) break;
                target = target.parentElement;
            }
            target = target || document.scrollingElement;
            // A second scrollTo at the bottom would not fire a scroll event.
            if (target.scrollTop > 0 &&
                target.scrollTop + target.clientHeight >= target.scrollHeight - 1) {
                target.scrollBy({top: -target.clientHeight / 2, behavior: 'instant'});
                await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
            }
            target.scrollTo({top: target.scrollHeight, behavior: 'instant'});
            return target === document.scrollingElement ? 'document' : target.className || target.tagName;
        }""", timeout=5000,
    )


def discover_cards(page, url, location, limited):
    """Yield each listing once, regardless of which UIDs already exist in Redis."""
    _open_results(page, url, location)
    seen = set()
    cards = _new_cards(page, location, seen)
    if not cards:
        raise RuntimeError("The results page contained no valid Divar listing links")
    yield cards
    if limited:
        logger.info("First batch complete. LIMITED_MAX_FILES is enabled.")
        return

    idle = scrolls = 0
    while idle < MAX_IDLE_SCROLLS:
        target = _scroll_results(page)
        scrolls += 1
        deadline = time.monotonic() + SCROLL_WAIT_MS / 1000
        while True:
            page.wait_for_timeout(250)
            cards = _new_cards(page, location, seen)
            if cards or time.monotonic() >= deadline:
                break
        idle = 0 if cards else idle + 1
        logger.info("Scroll %d on %s found %d new listings (%d total, %d idle attempts)",
                    scrolls, target, len(cards), len(seen), idle)
        if cards:
            yield cards
    logger.info("Stopped after %d consecutive scrolls without new listing IDs.", idle)
