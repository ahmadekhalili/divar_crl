# Django worker

Compose runs the Django worker that reads listings from Redis and saves them
to PostgreSQL. Run the crawler on the host. See the [project setup](../README.md)
for the shared Docker network, database containers and `.env` settings.

From the project root, build the worker, apply migrations and start it.

```sh
docker compose -f docker/docker-compose.yml build worker
docker compose -f docker/docker-compose.yml run --rm worker python manage.py migrate --skip-checks
docker compose -f docker/docker-compose.yml up -d worker
docker compose -f docker/docker-compose.yml logs -f worker
```

See the [worker guide](../docs/crawl-worker.md) for recovery procedures and
isolated tests with disposable Redis and PostgreSQL containers.
