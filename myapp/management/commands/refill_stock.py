from django.core.management.base import BaseCommand
from myapp.models import refill_daily_stock_if_due


class Command(BaseCommand):
    help = "Top up all products' stock back to 500 for the daily 12:05 AM IST refill cycle."

    def handle(self, *args, **options):
        count = refill_daily_stock_if_due()
        self.stdout.write(self.style.SUCCESS(f"Refilled stock for {count} product(s)."))
