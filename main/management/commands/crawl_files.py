from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from main.crawl import get_cards_list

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

    def add_arguments(self, parser):
        parser.add_argument("--yes", "-y", action="store_true", help="Skip the confirmation prompt.")

    def confirm(self, question: str) -> bool:
        # example: Are you sure you want to search "kianshahr"? (type y or yes to continue crawling) [y/N]:
        if not sys.stdin.isatty():
            self.stdout.write(self.style.WARNING("No TTY detected; use --yes to run non-interactively."))
            return False
        try:
            answer = input(f"{question} [y/N]: ")
        except (EOFError, KeyboardInterrupt):
            return False
        return answer.strip().lower() in {"y", "yes"}

    def handle(self, *args, **options):
        # When you press Ctrl+C, OS sends SIGINT signal and so calls self.signal_handler
        signal.signal(signal.SIGINT, self.signal_handler)
        signal.signal(signal.SIGTERM, self.signal_handler)

        if not options["yes"]:
            question = (
                f'Are you sure you want to search "{settings.LOCATION_TO_SEARCH}"? '
                f'(type y or yes to continue crawling)'
            )
            if not self.confirm(question):
                self.stdout.write(self.style.WARNING("Aborted."))
                return

        try:
            added = get_cards_list(settings.LOCATION_TO_SEARCH, settings.LIMITED_MAX_FILES)
        except Exception as error:
            logger.exception("Listing discovery failed")
            raise CommandError(f"Listing discovery failed: {error}") from error
        logger.info("Listing discovery complete. Queued %d new listings.", added)
