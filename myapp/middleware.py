import threading

from django.conf import settings

from .models import current_refill_cycle_date, refill_daily_stock_if_due
from .order_csv_sync import ensure_current_period_csvs


class DailyStockRefillMiddleware:
    """Ensure daily 12:05 AM IST stock refill to 500 runs automatically once per cycle."""

    _last_checked_cycle = None
    _last_csv_cycle = None
    _cycle_lock = threading.Lock()

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path.startswith(("/api/", "/static/", "/media/")):
            return self.get_response(request)
        cycle_date = current_refill_cycle_date()
        csv_enabled = getattr(settings, "ENABLE_ORDER_CSV_SYNC", False)
        if (
            DailyStockRefillMiddleware._last_checked_cycle != cycle_date
            or (csv_enabled and DailyStockRefillMiddleware._last_csv_cycle != cycle_date)
        ):
            with DailyStockRefillMiddleware._cycle_lock:
                if DailyStockRefillMiddleware._last_checked_cycle != cycle_date:
                    refill_daily_stock_if_due()
                    DailyStockRefillMiddleware._last_checked_cycle = cycle_date
                if csv_enabled and DailyStockRefillMiddleware._last_csv_cycle != cycle_date:
                    ensure_current_period_csvs(cycle_date)
                    DailyStockRefillMiddleware._last_csv_cycle = cycle_date
        return self.get_response(request)
