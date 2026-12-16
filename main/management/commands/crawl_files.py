from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from main.crawl import get_cards_urluid

import sys
import signal
import logging
import threading

logger = logging.getLogger('web')


class Command(BaseCommand):
    help = "Queue property listing URLs in Redis."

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

        try:
            added = get_cards_urluid(settings.LOCATION_TO_SEARCH, settings.LIMITED_MAX_FILES)
        except Exception as error:
            logger.exception("Listing discovery failed")
            raise CommandError(f"Listing discovery failed: {error}") from error
        logger.info("Listing discovery complete. Queued %d new listings.", added)
