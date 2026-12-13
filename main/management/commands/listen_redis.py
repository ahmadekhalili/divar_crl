import signal
import threading

from django.core.management.base import BaseCommand

from main.services.redis_consumer import listen_redis


class Command(BaseCommand):
    help = "Persist crawled Redis stream records to PostgreSQL"
    # No HTTP or browser dependencies are needed by this command.
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument(
            "--once", action="store_true",
            help="Drain available and eligible pending messages, then exit.",
        )

    def handle(self, *args, **options):
        stop_event = threading.Event()
        previous_handlers = {}

        def stop(signum, frame):
            stop_event.set()

        for signum in (signal.SIGINT, signal.SIGTERM):
            previous_handlers[signum] = signal.signal(signum, stop)
        try:
            listen_redis(stop_event=stop_event, once=options["once"])
        finally:
            for signum, handler in previous_handlers.items():
                signal.signal(signum, handler)
            self.stdout.write(self.style.SUCCESS("Redis consumer stopped"))
