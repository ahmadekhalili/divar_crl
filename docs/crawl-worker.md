# Crawl persistence

The supported path is `crawl -> Redis data_stream -> Django worker -> PostgreSQL`.
The admin panel and the application's listing
views use the same PostgreSQL models: `Apartment`, `Vila`, and `ZaminKolangy`.

## Start the worker

The existing Redis and PostgreSQL containers must be running on `fastapi-network`.
The `.env` file supplies `POSTGRES_DBNAME`, `POSTGRES_USERNAME`, and
`POSTGRES_USERPASS`. Build and migrate before starting the worker:

```sh
docker compose -f docker/docker-compose.yml build worker
docker compose -f docker/docker-compose.yml run --rm worker python manage.py migrate --skip-checks
docker compose -f docker/docker-compose.yml up -d worker
docker compose -f docker/docker-compose.yml logs -f worker
```

`restart: unless-stopped` restarts the worker after a process crash or Docker daemon
restart. SIGTERM/SIGINT finish the current database operation and stop polling.
The worker image uses a non-root user (UID 10001). On Linux, ensure this user can
write to the bind-mounted `logs` directory. No browser packages are required.

The container runs the Django consumer internally. Do not start a second
`listen_redis` process on the host; the container owns `cards.log`.
Continue running `python manage.py crawl` on Windows/WSL as before.
For maintenance only, after stopping the long-running worker, its `--once` option
drains new and eligible pending messages without waiting for retry delays:

```sh
docker compose -f docker/docker-compose.yml stop worker
docker compose -f docker/docker-compose.yml run --rm worker python manage.py listen_redis --once
docker compose -f docker/docker-compose.yml up -d worker
```

## Configuration

| Environment variable | Default | Purpose |
| --- | --- | --- |
| `DJANGO_REDIS_HOST` | `127.0.0.1` | Crawler/worker Redis host; Compose sets `redis` |
| `REDIS_PORT` | `6379` | Redis port |
| `REDIS_DB` | `0` | Redis logical database; producer and worker must agree |
| `REDIS_PASS` | empty | Optional Redis password |
| `POSTGRES_HOST` | `127.0.0.1` | Compose sets `postgres` |
| `POSTGRES_PORT` | `5432` | PostgreSQL port |
| `CRAWL_STREAM` | `data_stream` | Source stream |
| `CRAWL_CONSUMER_GROUP` | `django_group` | Existing PostgreSQL consumer group |
| `CRAWL_DEAD_LETTER_STREAM` | `data_stream:failed` | Failed payload archive |
| `CRAWL_STREAM_RETENTION_SECONDS` | `86400` | Minimum replay window for acknowledged source entries. Set to `0` to disable trimming. |
| `CRAWL_STREAM_RETENTION_AFTER_ID` | empty | Enable retention for IDs strictly after this boundary. Use `0-0` on a fresh stream. |
| `CRAWL_RETRY_IDLE_MS` | `60000` | Minimum idle time before recovering pending work |
| `CRAWL_MAX_DELIVERIES` | `5` | Delivery limit for invalid payloads |
| `CRAWL_PAGE_ATTEMPTS` | `3` | Bounded attempts to obtain a real, nonempty title |
| `CRAWL_TITLE_TIMEOUT_MS` | `10000` | Wait for title hydration on each page attempt |

Leave `DJANGO_REDIS_HOST` unset for a local Windows/WSL crawler.
MongoDB credentials are optional for the PostgreSQL pipeline.

## Delivery and recovery

- A message is acknowledged only after its PostgreSQL transaction commits.
- The existing `django_group` is reused; a missing group starts at stream ID `0`
  so existing backlog is not skipped.
- `XAUTOCLAIM` recovers pending messages, including messages assigned to dead
  consumers. One message is claimed at a time, alternating with new messages.
- Unique `uid` values and row locks prevent duplicate rows. Divar tracking query
  strings in legacy UIDs are stripped. `last_crawled_at` prevents an older or equal
  snapshot from overwriting newer data or manual edits made since that snapshot.
- Records without a usable title/UID remain pending for retry. At the delivery limit, the original
  payload and its error are copied to `data_stream:failed` before acknowledgement.
  This transfer is atomic and checks consumer ownership. Failure to archive leaves
  the message pending. Redis/PostgreSQL outages and missing migrations are retried
  with backoff rather than archived as invalid data.
- When a retention boundary is configured, the worker checks source entries in
  batches about once a minute. With Redis 8.2 or newer, `XDELEX ACKED` removes
  entries past the boundary and older than the replay window only after all
  consumer groups acknowledge them. To preserve an existing stream during an
  upgrade, set the boundary to its `last-generated-id` at cutover. The failed
  stream remains available for manual recovery.
- Configure persistent Redis storage (for example AOF and a persistent volume)
  and normal PostgreSQL backups. Worker acknowledgement alone cannot protect an
  unpersisted Redis queue from loss of the Redis host.

Image URLs, existing local image paths, map paths and nested metadata are stored.
The worker does not download images: a CDN outage must not prevent an otherwise
valid listing from reaching PostgreSQL. The existing listing UI uses `image_srcs`.

## Required and optional data

Only `title` and `uid` are required to persist a listing. Missing UIDs are recovered
from the listing URL path; query strings and fragments are never part of identity.
If the URL is absent but the UID is known, `/v/{uid}` is reconstructed. Disagreeing
UIDs and redirected listing identities are rejected rather than silently mixed.

Before optional scraping begins, the crawler navigates with `domcontentloaded`,
then waits for actual nonempty title text. It supports title heading variants and
listing-specific Open Graph/JSON-LD metadata. Temporary failures use bounded
backoff and retries. A deleted/unavailable page is terminal; titles and images of
its recommended listings are never used as substitutes. Failure diagnostics are
saved under `media/file_{uid}/crawl_failure/` when possible.

A valid title/UID pair is frozen before scraping optional fields. Optional
extraction/serialization errors do not discard it. The worker replaces invalid
optional typed values with defaults, records each affected field in `crawl_errors`,
and keeps the original payload in `raw_data`. Missing expected optional values
(area, sale/rental prices, time/address and category-specific attributes) are
reported in `crawl_warnings`. Full raw data is visible in the admin detail page.

`total_price` (the listing's total price) and `price_per_meter` are stored as
PostgreSQL `numeric(24,2)` / Python `Decimal`, in tomans. Raw crawler drafts remain
text so the original currency formatting is preserved in `raw_data`; the worker
normalizes Persian/Arabic digits, grouping separators, decimal separators and
thousand/million/billion units. Explicit rial amounts are divided by ten using
Decimal arithmetic. No binary floating-point calculation or silent rounding is
used. Unspecified/negotiable amounts become NULL, never zero; invalid amounts also
become NULL with a field-specific error, without rejecting the listing.

The original price formatting is retained in both admin interfaces, including
their text inputs. Edited numeric values use grouped Persian digits and the toman
suffix. Numeric zero remains distinguishable from a missing/negotiable price.
Migration `0004_decimal_prices` converts existing text prices, preserves their
original text/metadata in `raw_data`, and supports reversal. Database constraints
prevent negative prices. Its `parse_toman_v1` conversion contract is versioned;
keep v1 available when adding a future conversion version.

After title/identity attempts are exhausted, the crawler queues one terminal
failure instead of inserting an incomplete property. The worker archives it in
the failed stream and emits one failure summary. No title or UID is fabricated.

## Admin and monitoring

Open `/admin/` in the existing Django server. All three property models show UID,
title, neighborhood, rent/sale, area, price, expiration, crawl status and last crawl
time. Search by UID/title/neighborhood/agency; filter by rent/sale, expiration,
personal listings or crawl errors. Detail pages group property attributes, prices,
images/maps, and read-only crawl errors/warnings/timestamps. Existing rows show an
unknown crawl status until ingested by the new worker.

```sh
docker exec redis redis-cli XINFO GROUPS data_stream
docker exec redis redis-cli XPENDING data_stream django_group
docker exec redis redis-cli XLEN data_stream:failed
```

Group `lag` measures unread messages; `pending` measures delivered but unacknowledged
messages. `Queued crawl ...` in `web.log` means Redis accepted the payload;
`PostgreSQL committed ...` means the worker saved and acknowledged it.

Only the worker writes `cards.log`, and only for a final acknowledged result:

```text
2026-11-02 16:00:00,123 - ✅ - (uid=example, url=https://divar.ir/v/example)  errors: []  warns: []
2026-11-02 16:00:01,123 - ✅⚠️ - (uid=example, url=https://divar.ir/v/example)  errors: []  warns: ['metraj: not available in extracted data']
2026-11-02 16:00:02,123 - ❌ - (uid=example, url=https://divar.ir/v/example)  errors: ['Map unavailable']  warns: []
```

The historical symbols are preserved: a persisted partial card with extraction
errors uses `❌`; warnings alone use `✅⚠️`. A failed mandatory title/UID also uses
`❌`, but is archived without creating an incomplete property. Progress and retry
tracebacks belong only in `web.log`. A duplicate processing attempt whose `XACK`
returns zero cannot emit another card summary. File logging is an operational
summary, not a transactional audit: a process crash between acknowledgement and
file write can omit a line. Redis/PostgreSQL state remains authoritative.

Inspect failed entries locally with `XRANGE data_stream:failed - + COUNT 10`.
After correcting the cause, republish their original `data` and `file_crawl_extra`
fields to `data_stream` with `XADD` and verify the database row.
Retain the failed archive until recovery has been verified. Use the
`PostgreSQL committed` line in `web.log` to verify a replay; `cards.log` keeps its
original format without message IDs.

## Isolated verification

This Compose project builds the worker and starts disposable Redis/PostgreSQL
instances on a separate network with no host ports or production data:

```sh
docker compose -f docker/compose.test.yml up --build --abort-on-container-exit --exit-code-from worker-tests
docker compose -f docker/compose.test.yml down --volumes
```

The suite checks all model categories, nested/raw data, optional-field tolerance,
mandatory title/UID, one-line card summaries, PostgreSQL row-lock concurrency,
duplicate and old messages, pending-message recovery, failed-message archiving,
archive/acknowledgement failures, infrastructure outages, graceful shutdown, and
admin list/detail/search/filter behavior. Browser-dependent extraction regressions
are skipped in this minimal worker image. Run them with the installed crawler
environment (Playwright and its Chromium must be installed):

```sh
python -m unittest main.test_crawl_integrity -v
```

These browser tests intercept all requests with local HTML; they never contact
Divar. They check delayed hydration, changed selectors, metadata fallbacks, deleted
pages with recommended cards, wrong-listing redirects, retry recovery and optional
extraction failures.
