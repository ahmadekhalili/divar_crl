from django.core.management.base import BaseCommand

from main.services.redis_consumer import listen_redis


class Command(BaseCommand):
    help = "Persist crawled Redis stream records to PostgreSQL"

    def handle(self, *args, **options):
        try:
            listen_redis()
        except KeyboardInterrupt:
            self.stdout.write(self.style.SUCCESS("Redis consumer stopped"))
