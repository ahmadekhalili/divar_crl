# 🏠 Divar CRL - Real Estate Crawler

A Django crawler for Divar real estate listings. Browse apartments, villas and land in [Django admin](http://localhost:8000/admin/).

## 🏗️ How It Works

1. **Crawl** — Extract queue listing with `main/crawl.py/get_cards_urluid.py`. Extract details for each queued listing with [`main/crawl_pipeline.py → card.run(page)`](main/crawl_pipeline.py#L36).
2. **Redis** — [`crawl_and_publish()`](main/crawl_pipeline.py#L14) writes each result to `data_stream` via [`main/redis_client.py → add_final_card_to_redis()`](main/redis_client.py#L37).
3. **PostgreSQL** — The worker saves listings by `uid` with [`main/services/redis_consumer.py → save_to_postgres()`](main/services/redis_consumer.py#L54).

## 🚀 Getting Started

### 1. 📦 Required Services

Run these commands from the project root. The crawler runs locally. Redis, PostgreSQL and the Django worker share the Docker network `fastapi-network`.

```bash
# Install the crawler and browser locally
python -m pip install -r requirements.txt
python -m playwright install chromium

# First run only — skip existing resources and replace change-me with your password
docker network create fastapi-network
docker run -d --name redis --network fastapi-network \
  -p 127.0.0.1:6379:6379 -v redis_data:/data redis/redis-stack-server:latest
docker run -d --name postgres --network fastapi-network \
  -e POSTGRES_USER=postgres -e POSTGRES_PASSWORD=change-me -e POSTGRES_DB=divar \
  -p 127.0.0.1:5432:5432 -v postgres-divar-data:/var/lib/postgresql/data postgres:16

# Resume existing containers
docker start redis postgres
```

### 2. 🔑 Environment Configuration

Create `.env` in the project root. Replace `change-me` in both the Docker command and `.env` with the same password.

```env
# 🔑 Database credentials
REDIS_PASS=
POSTGRES_DBNAME=divar
POSTGRES_USERNAME=postgres
POSTGRES_USERPASS=change-me

# 📁 Map screenshots
screenshot_map_path=media/file_{uid}/file_mapes

# Optional SOCKS5 proxy for Playwright
# HTTP_PROXY=socks5://127.0.0.1:1080
```

### 3. 🎯 Crawler Settings

Set the target in [`divar_crl/settings.py`](divar_crl/settings.py). `FILES_URL(CATEGORY, IS_EJARE)` builds the Divar search URL.

```python
CATEGORY = "apartment"  # Options: 'apartment', 'zamin_kolangy', 'vila'
IS_EJARE = False        # True for rent, False for sale (zamin_kolangy is sale only)
MAX_FILE_CRAWL = 4      # Listings per run, or None to drain the queue
HEADLESS = True         # Set to False to watch the browser
```

### 4. 🏃‍♂️ Start the Worker and Crawler

```bash
# Build the worker, apply migrations, then start automatic processing
docker compose -f docker/docker-compose.yml build worker
docker compose -f docker/docker-compose.yml run --rm worker python manage.py migrate --skip-checks
docker compose -f docker/docker-compose.yml up -d worker  # Runs listen_redis in the container

# Run locally in this order
python manage.py crawl_files  # 🔍 Queue new URLs in uid_url_list and skip UIDs in unique_uid
python manage.py crawl        # 🏠 Crawl queued listings and publish results to Redis

# Django admin
python manage.py createsuperuser  # First run only
python manage.py runserver        # http://localhost:8000/admin/
```

`crawl_files` calls [`get_cards_urluid()`](main/crawl.py#L1459) with `کیانشهر` by default. Set `location_to_search = False` in [`crawl_files.py`](main/management/commands/crawl_files.py#L35) to search all neighborhoods.

## 📝 Logging & Recovery

- **`logs/web.log`** — `Queued crawl` confirms Redis received the result. `PostgreSQL committed` confirms the worker saved it.
- **`logs/cards.log`** — The worker logs each acknowledged result with its UID, URL, errors and warnings (`✅` success, `✅⚠️` warnings, `❌` errors).

See the [worker guide](docs/crawl-worker.md) for queue monitoring, failed listings and integration tests.
