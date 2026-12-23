"""Idempotent cloud database bootstrap command for Vercel / fresh PostgreSQL deploys.

Uses batched ``bulk_create`` (instead of row-by-row ``loaddata``) so seeding completes
in ~1-2 seconds even over cross-region WAN connections.

Safe to run on every build:
- Always applies pending migrations (``migrate --noinput``).
- Seeds the 544-product catalog, variants, coupons, BotFAQs, and 20 testimonials
  ONLY when the database has no products yet (never overwrites live data/orders/users).
- If migration 0041 inserted 450 testimonials on a brand-new DB with zero orders,
  trims Testimonials down to the 20 curated entries so free-tier storage stays lean.
"""

from collections import defaultdict
from pathlib import Path

from django.conf import settings
from django.core import serializers
from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.core.management.color import no_style
from django.db import connection, transaction

from myapp.models import (
    BotFAQ,
    Category,
    Colour_fillter,
    Coupon,
    Order,
    ProductVariant,
    Testimonial,
    new_products,
    size_fillter,
)


SEED_FILE = Path(settings.BASE_DIR) / "myapp" / "seed" / "clean_seed.json"
MAX_SEED_TESTIMONIALS = 20

MODEL_INSERT_ORDER = [
    Category,
    Colour_fillter,
    size_fillter,
    new_products,
    ProductVariant,
    Coupon,
    BotFAQ,
    Testimonial,
]


class Command(BaseCommand):
    help = "Run migrations and batch-seed initial catalog (544 products + 20 testimonials) on an empty database."

    def handle(self, *args, **options):
        self.stdout.write("Applying database migrations...", ending="\n")
        self.stdout.flush()
        call_command("migrate", interactive=False, verbosity=1)

        if not SEED_FILE.exists():
            self.stdout.write(self.style.WARNING(f"Seed file not found: {SEED_FILE}; skipping seed."))
            return

        has_products = new_products.objects.exists()
        has_orders = Order.objects.exists()

        if not has_products:
            self.stdout.write("Empty catalog detected — batch-seeding clean catalog (544 products + 20 testimonials)...")
            self.stdout.flush()
            raw_json = SEED_FILE.read_text(encoding="utf-8")
            grouped = defaultdict(list)
            for deserialized in serializers.deserialize("json", raw_json):
                grouped[deserialized.object.__class__].append(deserialized.object)

            with transaction.atomic():
                # Clear auto-seeded rows from data migrations so fixture PKs load cleanly.
                Testimonial.objects.all().delete()
                BotFAQ.objects.all().delete()
                Coupon.objects.all().delete()
                for model_cls in MODEL_INSERT_ORDER:
                    objs = grouped.get(model_cls, [])
                    if objs:
                        model_cls.objects.bulk_create(objs, batch_size=500, ignore_conflicts=True)
            self._reset_postgres_sequences()
            self.stdout.write(
                self.style.SUCCESS(
                    f"Seed complete: products={new_products.objects.count()}, "
                    f"variants={ProductVariant.objects.count()}, "
                    f"testimonials={Testimonial.objects.count()}, "
                    f"coupons={Coupon.objects.count()}, faqs={BotFAQ.objects.count()}"
                )
            )
            self.stdout.flush()
            return

        # Safety net: if a fresh DB ran migration 0041 without clearing testimonials yet.
        if not has_orders and Testimonial.objects.count() > MAX_SEED_TESTIMONIALS:
            keep_ids = list(
                Testimonial.objects.order_by("-rating", "id")
                .values_list("id", flat=True)[:MAX_SEED_TESTIMONIALS]
            )
            deleted, _ = Testimonial.objects.exclude(id__in=keep_ids).delete()
            self.stdout.write(f"Trimmed {deleted} extra testimonials; keeping {MAX_SEED_TESTIMONIALS}.")
        else:
            self.stdout.write(
                f"Catalog already initialized (products={new_products.objects.count()}, "
                f"testimonials={Testimonial.objects.count()}, orders={Order.objects.count()}); skipping seed."
            )
        self.stdout.flush()

    def _reset_postgres_sequences(self):
        if connection.vendor != "postgresql":
            return
        sql_statements = connection.ops.sequence_reset_sql(no_style(), MODEL_INSERT_ORDER)
        if sql_statements:
            with connection.cursor() as cursor:
                for sql in sql_statements:
                    cursor.execute(sql)
            self.stdout.write("PostgreSQL sequences reset successfully.")
            self.stdout.flush()
