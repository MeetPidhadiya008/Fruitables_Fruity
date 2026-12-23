"""Management command to backfill existing orders into the Power BI Push Dataset."""

from django.core.management.base import BaseCommand

from myapp.models import Order
from myapp.powerbi_sync import _is_unpaid_online_draft, dispatch_order_event_now


class Command(BaseCommand):
    help = "Push existing finalized/cancelled orders into the Power BI Push Dataset and event log."

    def add_arguments(self, parser):
        parser.add_argument(
            "--limit",
            type=int,
            default=0,
            help="Maximum number of most-recent finalized orders to sync (0 = all).",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Show how many orders would be synced without creating event logs or pushing.",
        )

    def handle(self, *args, **options):
        orders = [
            o
            for o in Order.objects.prefetch_related("items").order_by("created_at", "id")
            if not _is_unpaid_online_draft(o)
        ]
        limit = options.get("limit") or 0
        if limit > 0:
            orders = orders[-limit:]

        if options["dry_run"]:
            self.stdout.write(self.style.NOTICE(f"Dry run: {len(orders)} finalized order(s) would be synced."))
            return

        synced = 0
        for ord_obj in orders:
            ev_type = (
                "ORDER_CANCELLED"
                if (ord_obj.order_status == "Cancelled" or ord_obj.payment_status == "Cancelled")
                else "MANUAL_SYNC"
            )
            if dispatch_order_event_now(ord_obj.id, ev_type):
                synced += 1

        self.stdout.write(self.style.SUCCESS(f"Synced {synced} order event(s) for Power BI."))
