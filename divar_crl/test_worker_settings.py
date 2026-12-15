"""Focused worker/admin tests; never use the application's live database."""

import atexit
import logging
import os
import tempfile

_TEST_LOGS = tempfile.TemporaryDirectory(prefix="divar-tests-")
# On Windows the log handles must close before TemporaryDirectory cleans up.
atexit.register(logging.shutdown)
os.environ["DIVAR_LOG_DIR"] = _TEST_LOGS.name

for variable in ("POSTGRES_DBNAME", "POSTGRES_USERNAME", "POSTGRES_USERPASS"):
    os.environ.setdefault(variable, "worker_tests")

from .settings import *  # noqa: F403

ROOT_URLCONF = os.environ.get("CRAWL_TEST_ROOT_URLCONF", "main.test_admin")
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
if os.environ.get("WORKER_TEST_POSTGRES_HOST"):
    DATABASES = {"default": {
        "ENGINE": "django.db.backends.postgresql",
        "HOST": os.environ["WORKER_TEST_POSTGRES_HOST"],
        "PORT": "5432",
        "NAME": "worker_tests",
        "USER": "worker_tests",
        "PASSWORD": "worker_tests",
    }}
else:
    DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}}
