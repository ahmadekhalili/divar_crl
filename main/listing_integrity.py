"""Validate identity separately from optional scraped fields and page timing."""

import logging
import re
from urllib.parse import unquote, urljoin, urlsplit, urlunsplit


logger = logging.getLogger("web")
UID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


class CriticalListingError(ValueError):
    pass


class ListingUnavailable(CriticalListingError):
    pass


def clean_title(value):
    if not isinstance(value, str):
        raise CriticalListingError("Missing title")
    title = " ".join(value.split()).strip("\u200b\u200e\u200f\ufeff")
    if not re.sub(r"[\s\u200b-\u200f\u2060\ufeff]", "", title):
        raise CriticalListingError("Missing title")
    return title


def listing_identity(uid, url):
    """A Divar token comes from the URL path, never its query or a random UUID."""
    uid = uid.strip().split("?", 1)[0] if isinstance(uid, str) else ""
    if not url:
        if not UID_PATTERN.fullmatch(uid):
            raise CriticalListingError("Missing or invalid uid")
        return uid, f"https://divar.ir/v/{uid}"
    if not isinstance(url, str):
        raise CriticalListingError("Invalid listing URL")
    parts = urlsplit(urljoin("https://divar.ir", url.strip()))
    if parts.scheme not in ("http", "https") or parts.hostname not in ("divar.ir", "www.divar.ir"):
        raise CriticalListingError("Listing URL must point to divar.ir")
    if parts.username or parts.password or parts.port not in (None, 80, 443):
        raise CriticalListingError("Invalid listing URL authority")
    path = parts.path.rstrip("/")
    token = unquote(path.rsplit("/", 1)[-1])
    if not path.startswith("/v/") or not UID_PATTERN.fullmatch(token):
        raise CriticalListingError("Missing or invalid uid in listing URL")
    if uid and uid != token:
        raise CriticalListingError(f"Listing uid does not match URL: {uid} != {token}")
    return token, urlunsplit(("https", "divar.ir", path, "", ""))


def required_listing_data(data):
    """Only title and uid are mandatory; reconstruct an absent URL from uid."""
    if not isinstance(data, dict):
        raise CriticalListingError("Listing payload must be an object")
    result = dict(data)
    title = clean_title(result.get("title"))
    uid = result.get("uid")
    url = result.get("url")
    if not url or (isinstance(url, str) and urlsplit(url).hostname in ("divar.ir", "www.divar.ir")):
        uid, url = listing_identity(uid, url)
    else:
        # Preserve support for non-Divar fixtures/imports with their own URLs.
        uid = uid.strip().split("?", 1)[0] if isinstance(uid, str) else ""
        if not UID_PATTERN.fullmatch(uid):
            raise CriticalListingError("Missing or invalid uid")
    result.update(uid=uid, title=title, url=url)
    return result


# One wait observes all supported selectors. Empty skeleton headings do not pass.
# Deleted pages contain recommended listings; they must never become fallbacks.
TITLE_STATE_SCRIPT = """() => {
    const normalize = text => (text || '').replace(/\\s+/g, ' ').trim()
        .replace(/^[\\u200b-\\u200f\\u2060\\ufeff]+|[\\u200b-\\u200f\\u2060\\ufeff]+$/g, '').trim();
    const removed = ['این صفحه حذف شده یا وجود ندارد', 'این آگهی حذف شده است',
        'آگهی مورد نظر یافت نشد', 'این آگهی دیگر در دسترس نیست'];
    const body = normalize(document.body ? document.body.innerText : '')
        .replace(/[\\u200b-\\u200f]/g, ' ').replace(/\\s+/g, ' ');
    if (removed.some(text => body.includes(text))) return {unavailable: true};
    const valid = text => text && !/^دیوار(?:\\s|[|:–-]|$)/.test(text) &&
        !removed.some(part => text.includes(part));
    const matchesListing = value => {
        if (!value) return false;
        try {
            const candidate = new URL(value, location.href);
            const token = path => decodeURIComponent(path.replace(/\\/+$/, '').split('/').pop());
            return ['divar.ir', 'www.divar.ir'].includes(candidate.hostname) &&
                token(candidate.pathname) === token(location.pathname);
        } catch (error) { return false; }
    };
    for (const selector of ['h1[class*="page-title__title"]', '[data-testid="post-title"]', 'main h1', 'h1']) {
        for (const node of document.querySelectorAll(selector)) {
            const text = normalize(node.textContent);
            if (node.getClientRects().length && valid(text)) return {title: text, source: selector};
        }
    }
    for (const node of document.querySelectorAll('meta[property="og:title"]')) {
        const text = normalize(node.content).replace(/\\s*[|–-]\\s*دیوار$/, '').trim();
        const canonical = document.querySelector('meta[property="og:url"]');
        if (valid(text) && canonical && matchesListing(canonical.content)) return {title: text, source: 'og:title'};
    }
    for (const node of document.querySelectorAll('script[type="application/ld+json"]')) {
        try {
            const root = JSON.parse(node.textContent);
            const objects = Array.isArray(root) ? root : (root['@graph'] || [root]);
            for (const item of objects) {
                if (!item || typeof item !== 'object') continue;
                const types = [].concat(item['@type'] || []);
                if (!types.some(type => ['Product', 'RealEstateListing', 'Apartment', 'House', 'Residence'].includes(type))) continue;
                const text = normalize(item.name || item.headline);
                if (valid(text) && matchesListing(item.url || item['@id'])) return {title: text, source: 'json-ld'};
            }
        } catch (error) { /* ignore unrelated/malformed optional metadata */ }
    }
    return false;
}"""


def read_listing_title(page, timeout_ms=10000):
    handle = page.wait_for_function(TITLE_STATE_SCRIPT, timeout=timeout_ms)
    try:
        state = handle.json_value()
    finally:
        handle.dispose()
    if state.get("unavailable"):
        raise ListingUnavailable("Listing was deleted or is unavailable")
    return clean_title(state.get("title")), state.get("source")


def prepare_listing_page(page, uid, url, attempts=3, timeout_ms=10000, backoff_ms=1000):
    uid, url = listing_identity(uid, url)
    warnings = []
    last_error = None
    for attempt in range(attempts):
        try:
            response = page.goto(url, wait_until="domcontentloaded", timeout=60000)
            status = response.status if response is not None else 200
            if status in (404, 410):
                raise ListingUnavailable(f"Listing unavailable (HTTP {status})")
            if status >= 400:
                raise CriticalListingError(f"Listing request failed (HTTP {status})")
            listing_identity(uid, page.url)
            title, source = read_listing_title(page, timeout_ms)
            listing_identity(uid, page.url)  # Also catch a redirect during hydration.
            if source in ("og:title", "json-ld"):
                warnings.append(f"Title recovered from {source}")
            if attempt:
                warnings.append(f"Title recovered after {attempt + 1} page attempts")
            return title, warnings
        except ListingUnavailable:
            raise
        except Exception as error:
            last_error = error
            logger.warning("Listing readiness failed uid=%s attempt=%s/%s: %s", uid, attempt + 1, attempts, error)
            if attempt + 1 < attempts:
                page.wait_for_timeout(min(backoff_ms * 2 ** attempt, 5000))
    raise CriticalListingError(f"Unable to obtain title/identity after {attempts} attempts: {last_error}") from last_error
