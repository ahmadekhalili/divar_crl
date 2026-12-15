from concurrent.futures import ThreadPoolExecutor, as_completed
from django.core.management.base import BaseCommand
from django.db import close_old_connections
from django.conf import settings

from main.serializers import FileMongoSerializer
from main.crawl import get_cards_urluid, crawl_files, get_cards_urluid

import sys
import signal
import logging
import threading

logger = logging.getLogger('web')


class Command(BaseCommand):
    help = "get files list (properties)"

    def __init__(self):
        super().__init__()
        self.shutdown_event = threading.Event()

    def signal_handler(self, signum, frame):
        self.stdout.write(self.style.WARNING('Received interrupt signal. Shutting down...'))
        self.shutdown_event.set()
        sys.exit(0)

    def handle(self, *args, **options):
        # When you press Ctrl+C, OS sends SIGINT signal and so calls self.signal_handler
        signal.signal(signal.SIGINT, self.signal_handler)
        signal.signal(signal.SIGTERM, self.signal_handler)

        max_files = settings.MAX_FILE_CRAWL
        location_to_search = 'کیانشهر'

        #unique_cards_counts = get_cards_urluid(location_to_search)
        get_cards_urluid(location_to_search, settings.LIMITED_MAX_FILES)
        logger.info("All threads complete.")
