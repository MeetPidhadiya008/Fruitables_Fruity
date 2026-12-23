"""Automatic Daily, Monthly, and Yearly Order CSV Export Manager for Fruitables."""

import csv
from datetime import datetime, timedelta
from decimal import Decimal
import io
import logging
import os
from pathlib import Path
import threading
import time

from django.conf import settings
from django.db import connections, transaction
from django.utils import timezone

from .models import Order, OrderItem
from .powerbi_sync import (
    _is_unpaid_online_draft_values,
    _pending_online_draft_q,
    _to_local_iso,
)

logger = logging.getLogger(__name__)

_CSV_LOCK = threading.Lock()
_QUEUE_COND = threading.Condition()
_PENDING_ORDER_IDS = set()
_PENDING_DATES = set()
_WORKER_THREAD = None
_WORKER_BUSY = False


def _should_sync_immediately():
    explicit = getattr(settings, "ORDER_CSV_SYNC_IMMEDIATE", None)
    if explicit is not None:
        return bool(explicit)
    return bool(getattr(settings, "_RUNNING_TESTS", False))


def _coalescing_csv_worker():
    global _WORKER_BUSY
    while True:
        with _QUEUE_COND:
            while not _PENDING_ORDER_IDS and not _PENDING_DATES:
                _WORKER_BUSY = False
                _QUEUE_COND.notify_all()
                _QUEUE_COND.wait()
            _WORKER_BUSY = True

        # Small coalesce window so bursts of hundreds/thousands of orders merge into one sync per date.
        time.sleep(0.15)

        with _QUEUE_COND:
            batch_order_ids = list(_PENDING_ORDER_IDS)
            _PENDING_ORDER_IDS.clear()
            batch_dates = set(_PENDING_DATES)
            _PENDING_DATES.clear()

        try:
            dirty_dates = set(batch_dates)
            if batch_order_ids:
                # Query in chunks in case thousands of orders arrive in one 150ms burst.
                for idx in range(0, len(batch_order_ids), 2000):
                    chunk = batch_order_ids[idx : idx + 2000]
                    for order in Order.objects.filter(id__in=chunk).only("id", "created_at"):
                        dirty_dates.add(_order_local_dt(order).date())
            for target_date in sorted(dirty_dates):
                sync_csv_for_date(target_date)
        except Exception as exc:
            logger.warning("Background coalescing order CSV sync failed: %s", exc)
        finally:
            try:
                connections.close_all()
            except Exception:
                pass
            with _QUEUE_COND:
                if not _PENDING_ORDER_IDS and not _PENDING_DATES:
                    _WORKER_BUSY = False
                _QUEUE_COND.notify_all()


def _ensure_csv_worker_started():
    global _WORKER_THREAD
    if _WORKER_THREAD is None or not _WORKER_THREAD.is_alive():
        _WORKER_THREAD = threading.Thread(
            target=_coalescing_csv_worker,
            name="fruitables-order-csv-worker",
            daemon=True,
        )
        _WORKER_THREAD.start()


def enqueue_order_csv_sync(order_id=None, target_date=None):
    """Queue an order or date for non-blocking coalesced CSV sync."""
    with _QUEUE_COND:
        _ensure_csv_worker_started()
        if order_id:
            _PENDING_ORDER_IDS.add(int(order_id))
        if target_date:
            _PENDING_DATES.add(target_date)
        _QUEUE_COND.notify_all()


def flush_pending_csv_syncs(timeout=30.0):
    """Block until any queued async order CSV sync work completes. Used in tests and shutdowns."""
    deadline = time.monotonic() + float(timeout)
    with _QUEUE_COND:
        while _PENDING_ORDER_IDS or _PENDING_DATES or _WORKER_BUSY:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return False
            _QUEUE_COND.wait(timeout=remaining)
    return True

CSV_HEADERS = [
    "order_id",
    "order_date",
    "order_time",
    "created_at",
    "customer_name",
    "email",
    "mobile",
    "address",
    "city",
    "zipcode",
    "country",
    "order_status",
    "payment_method",
    "payment_status",
    "coupon_code",
    "discount_amount",
    "delivery_tip",
    "wallet_used",
    "total_amount",
    "net_revenue",
    "refund_status",
    "bank_refundable_amount",
    "wallet_refund_amount",
    "delivery_type",
    "delivery_slot",
    "total_items_qty",
    "item_summary",
    "cancelled_at",
]


def get_csv_root_dir():
    configured = getattr(settings, "ORDER_CSV_ROOT_DIR", None)
    if configured:
        return Path(configured)
    return Path(settings.BASE_DIR).resolve().parent.parent / "csv files"


def get_csv_folders():
    """Return and ensure root + daily, monthly, yearly folders exist."""
    root = get_csv_root_dir()
    folders = {
        "root": root,
        "daily": root / "daily",
        "monthly": root / "monthly",
        "yearly": root / "yearly",
    }
    for folder in folders.values():
        folder.mkdir(parents=True, exist_ok=True)
    return folders


def _order_local_dt(order):
    dt = order.created_at or timezone.now()
    if timezone.is_aware(dt):
        return timezone.localtime(dt)
    return timezone.make_aware(dt, timezone.get_current_timezone())


def _period_bounds_for_date(start_date, end_date_exclusive):
    tz = timezone.get_current_timezone()
    start_dt = timezone.make_aware(datetime(start_date.year, start_date.month, start_date.day), tz)
    end_dt = timezone.make_aware(datetime(end_date_exclusive.year, end_date_exclusive.month, end_date_exclusive.day), tz)
    return start_dt, end_dt


def _build_item_summary_map(items_qs):
    """Aggregate item quantities & display strings keyed by order_id in a single fast pass."""
    grouped = {}
    for oid, pname, vlabel, qty in items_qs.iterator(chunk_size=10000):
        q = int(qty or 0)
        part = f"{pname} ({vlabel or '1 kg'}) x{q}"
        entry = grouped.get(oid)
        if entry is None:
            grouped[oid] = [q, [part]]
        else:
            entry[0] += q
            entry[1].append(part)
    return {oid: (qty, ", ".join(parts)) for oid, (qty, parts) in grouped.items()}


def _order_values_to_csv_dict(row, items_map):
    local_dt = _aware_local_dt(row["created_at"])
    is_cancelled = 1 if (row["order_status"] == "Cancelled" or row["payment_status"] == "Cancelled") else 0
    is_pending_draft = 1 if (not is_cancelled and _is_unpaid_online_draft_values(row["payment_method"], row["payment_status"])) else 0

    total_dec = Decimal(str(row["total_amount"] or 0))
    wallet_dec = Decimal(str(row["wallet_used"] or 0))
    discount_dec = Decimal(str(row["discount_amount"] or 0))
    total_amt = round(float(total_dec), 2)
    wallet_amt = round(float(wallet_dec), 2)
    discount_amt = round(float(discount_dec), 2)
    tip_amt = round(float(Decimal(str(row["delivery_tip"] or 0))), 2)

    refund_status = row["refund_status"] or ""
    bank_refund_amt = (
        round(max(0.0, float((total_dec - wallet_dec).quantize(Decimal("0.01")))), 2)
        if (is_cancelled and row["refund_deadline"])
        else 0.0
    )
    wallet_refund_amt = (
        total_amt
        if (is_cancelled and "wallet" in refund_status.lower() and "no refund" not in refund_status.lower())
        else (wallet_amt if is_cancelled else 0.0)
    )
    net_revenue = 0.0 if (is_cancelled or is_pending_draft) else total_amt

    first_name = (row["first_name"] or "").strip()
    last_name = (row["last_name"] or "").strip()
    full_name = f"{first_name} {last_name}".strip()
    if not full_name:
        full_name = "Customer"

    total_items_qty, item_summary = items_map.get(row["id"], (0, f"Order #{row['id']}"))
    display_status = "Cancelled" if is_cancelled else (row["order_status"] or "Packing")

    return {
        "order_id": row["id"],
        "order_date": local_dt.strftime("%Y-%m-%d"),
        "order_time": local_dt.strftime("%H:%M:%S"),
        "created_at": _to_local_iso(row["created_at"]) or "",
        "customer_name": full_name,
        "email": (row["email"] or "").strip(),
        "mobile": (row["mobile"] or "").strip(),
        "address": (row["address"] or "").strip(),
        "city": (row["city"] or "").strip(),
        "zipcode": (row["zipcode"] or "").strip(),
        "country": (row["country"] or "").strip(),
        "order_status": display_status,
        "payment_method": row["payment_method"],
        "payment_status": row["payment_status"] or "Pending",
        "coupon_code": row["coupon_code"] or "",
        "discount_amount": discount_amt,
        "delivery_tip": tip_amt,
        "wallet_used": wallet_amt,
        "total_amount": total_amt,
        "net_revenue": net_revenue,
        "refund_status": refund_status,
        "bank_refundable_amount": round(bank_refund_amt, 2),
        "wallet_refund_amount": round(wallet_refund_amt, 2),
        "delivery_type": row["delivery_type"],
        "delivery_slot": row["delivery_slot"],
        "total_items_qty": total_items_qty,
        "item_summary": item_summary,
        "cancelled_at": _to_local_iso(row["cancelled_at"]) or "",
    }, local_dt.date()


def _aware_local_dt(dt):
    dt = dt or timezone.now()
    if timezone.is_aware(dt):
        return timezone.localtime(dt)
    return timezone.make_aware(dt, timezone.get_current_timezone())


_ORDER_CSV_FIELDS = (
    "id",
    "created_at",
    "first_name",
    "last_name",
    "email",
    "mobile",
    "address",
    "city",
    "zipcode",
    "country",
    "order_status",
    "payment_method",
    "payment_status",
    "coupon_code",
    "discount_amount",
    "delivery_tip",
    "wallet_used",
    "total_amount",
    "refund_status",
    "refund_deadline",
    "delivery_type",
    "delivery_slot",
    "cancelled_at",
)


def _fetch_finalized_rows_between(start_date, end_date_exclusive):
    start_dt, end_dt = _period_bounds_for_date(start_date, end_date_exclusive)
    items_qs = (
        OrderItem.objects.filter(order__created_at__gte=start_dt, order__created_at__lt=end_dt)
        .values_list("order_id", "product_name", "variant_label", "quantity")
        .order_by("order_id", "id")
    )
    items_map = _build_item_summary_map(items_qs)
    orders_qs = (
        Order.objects.exclude(_pending_online_draft_q())
        .filter(created_at__gte=start_dt, created_at__lt=end_dt)
        .values(*_ORDER_CSV_FIELDS)
        .order_by("created_at", "id")
    )
    return [_order_values_to_csv_dict(row, items_map)[0] for row in orders_qs.iterator(chunk_size=5000)]


def _write_csv_atomic(target_path, rows):
    target_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target_path.with_name(f".{target_path.name}.{threading.get_ident()}.tmp")
    with open(tmp_path, "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_HEADERS)
        writer.writeheader()
        writer.writerows(rows)
    os.replace(tmp_path, target_path)


def sync_csv_for_date(target_date):
    """Rewrite daily, monthly, and yearly order CSVs covering target_date."""
    if not target_date:
        target_date = timezone.localdate()
    try:
        folders = get_csv_folders()
        # Daily bounds
        d_start = target_date
        d_end = target_date + timedelta(days=1)
        # Monthly bounds
        m_start = target_date.replace(day=1)
        m_end = target_date.replace(year=target_date.year + 1, month=1, day=1) if target_date.month == 12 else target_date.replace(month=target_date.month + 1, day=1)
        # Yearly bounds
        y_start = target_date.replace(month=1, day=1)
        y_end = target_date.replace(year=target_date.year + 1, month=1, day=1)

        daily_file = folders["daily"] / f"orders_{target_date:%Y-%m-%d}.csv"
        monthly_file = folders["monthly"] / f"orders_{target_date:%Y-%m}.csv"
        yearly_file = folders["yearly"] / f"orders_{target_date:%Y}.csv"

        with _CSV_LOCK:
            _write_csv_atomic(daily_file, _fetch_finalized_rows_between(d_start, d_end))
            _write_csv_atomic(monthly_file, _fetch_finalized_rows_between(m_start, m_end))
            _write_csv_atomic(yearly_file, _fetch_finalized_rows_between(y_start, y_end))

        return {
            "daily": daily_file,
            "monthly": monthly_file,
            "yearly": yearly_file,
        }
    except Exception as exc:
        logger.warning("Failed syncing order CSV files for %s: %s", target_date, exc)
        return None


def _fetch_single_order_csv_row(order_id):
    row = (
        Order.objects.exclude(_pending_online_draft_q())
        .filter(id=order_id)
        .values(*_ORDER_CSV_FIELDS)
        .first()
    )
    if not row:
        return None
    items_qs = (
        OrderItem.objects.filter(order_id=order_id)
        .values_list("order_id", "product_name", "variant_label", "quantity")
        .order_by("id")
    )
    items_map = _build_item_summary_map(items_qs)
    return _order_values_to_csv_dict(row, items_map)[0]


def _serialize_single_csv_line(row_dict):
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=CSV_HEADERS)
    writer.writerow(row_dict)
    return buf.getvalue()


def _upsert_csv_file_fast(target_path, order_id, single_row, period_start, period_end):
    """Fast O(N text-scan) single-order CSV update when period file already exists; full SQL query only if missing."""
    if not target_path.exists():
        _write_csv_atomic(target_path, _fetch_finalized_rows_between(period_start, period_end))
        return

    prefix = f"{order_id},"
    q_prefix = f'"{order_id}",'
    with open(target_path, "r", encoding="utf-8-sig", newline="") as fh:
        lines = fh.readlines()

    header_line = lines[0] if lines else (",".join(CSV_HEADERS) + "\n")
    body_lines = [ln for ln in lines[1:] if not (ln.startswith(prefix) or ln.startswith(q_prefix))]
    if single_row is not None:
        body_lines.append(_serialize_single_csv_line(single_row))

    target_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target_path.with_name(f".{target_path.name}.{threading.get_ident()}.tmp")
    with open(tmp_path, "w", encoding="utf-8-sig", newline="") as fh:
        fh.write(header_line)
        fh.writelines(body_lines)
    os.replace(tmp_path, target_path)


def sync_csv_for_order_id(order_id):
    """Sync daily, monthly, and yearly CSVs for the date of the given Order ID quickly without 50k SQL re-scans."""
    if not order_id:
        return None
    order = Order.objects.filter(id=order_id).only("id", "created_at").first()
    if not order:
        return None
    target_date = _order_local_dt(order).date()
    try:
        folders = get_csv_folders()
        d_start = target_date
        d_end = target_date + timedelta(days=1)
        m_start = target_date.replace(day=1)
        m_end = target_date.replace(year=target_date.year + 1, month=1, day=1) if target_date.month == 12 else target_date.replace(month=target_date.month + 1, day=1)
        y_start = target_date.replace(month=1, day=1)
        y_end = target_date.replace(year=target_date.year + 1, month=1, day=1)

        daily_file = folders["daily"] / f"orders_{target_date:%Y-%m-%d}.csv"
        monthly_file = folders["monthly"] / f"orders_{target_date:%Y-%m}.csv"
        yearly_file = folders["yearly"] / f"orders_{target_date:%Y}.csv"

        single_row = _fetch_single_order_csv_row(order.id)
        with _CSV_LOCK:
            _write_csv_atomic(daily_file, _fetch_finalized_rows_between(d_start, d_end))
            _upsert_csv_file_fast(monthly_file, order.id, single_row, m_start, m_end)
            _upsert_csv_file_fast(yearly_file, order.id, single_row, y_start, y_end)

        return {
            "daily": daily_file,
            "monthly": monthly_file,
            "yearly": yearly_file,
        }
    except Exception as exc:
        logger.warning("Failed fast CSV sync for order %s: %s", order_id, exc)
        return None


def schedule_order_csv_sync(order_id):
    """Schedule CSV regeneration once the surrounding DB transaction commits."""
    if not order_id:
        return
    if _should_sync_immediately():
        transaction.on_commit(lambda oid=order_id: sync_csv_for_order_id(oid))
    else:
        transaction.on_commit(lambda oid=order_id: enqueue_order_csv_sync(order_id=oid))


def schedule_order_csv_sync_for_date(target_date):
    """Schedule CSV regeneration for an explicit date after commit."""
    if not target_date:
        target_date = timezone.localdate()
    if _should_sync_immediately():
        transaction.on_commit(lambda d=target_date: sync_csv_for_date(d))
    else:
        transaction.on_commit(lambda d=target_date: enqueue_order_csv_sync(target_date=d))


def ensure_current_period_csvs(target_date=None):
    """Ensure folders and CSV files for today's day, month, and year exist."""
    target_date = target_date or timezone.localdate()
    folders = get_csv_folders()
    daily_file = folders["daily"] / f"orders_{target_date:%Y-%m-%d}.csv"
    monthly_file = folders["monthly"] / f"orders_{target_date:%Y-%m}.csv"
    yearly_file = folders["yearly"] / f"orders_{target_date:%Y}.csv"
    if not (daily_file.exists() and monthly_file.exists() and yearly_file.exists()):
        return sync_csv_for_date(target_date)
    return {
        "daily": daily_file,
        "monthly": monthly_file,
        "yearly": yearly_file,
    }


def export_all_order_csvs(include_today=True):
    """Generate/refresh daily, monthly, and yearly CSVs across all order history."""
    folders = get_csv_folders()
    items_qs = OrderItem.objects.values_list("order_id", "product_name", "variant_label", "quantity").order_by("order_id", "id")
    items_map = _build_item_summary_map(items_qs)
    orders_qs = (
        Order.objects.exclude(_pending_online_draft_q())
        .values(*_ORDER_CSV_FIELDS)
        .order_by("created_at", "id")
    )

    daily_map = {}
    monthly_map = {}
    yearly_map = {}
    total_orders = 0
    for row in orders_qs.iterator(chunk_size=5000):
        csv_row, d = _order_values_to_csv_dict(row, items_map)
        daily_map.setdefault(f"{d:%Y-%m-%d}", []).append(csv_row)
        monthly_map.setdefault(f"{d:%Y-%m}", []).append(csv_row)
        yearly_map.setdefault(f"{d:%Y}", []).append(csv_row)
        total_orders += 1

    if include_today:
        today = timezone.localdate()
        daily_map.setdefault(f"{today:%Y-%m-%d}", [])
        monthly_map.setdefault(f"{today:%Y-%m}", [])
        yearly_map.setdefault(f"{today:%Y}", [])

    with _CSV_LOCK:
        for key, rows in daily_map.items():
            _write_csv_atomic(folders["daily"] / f"orders_{key}.csv", rows)
        for key, rows in monthly_map.items():
            _write_csv_atomic(folders["monthly"] / f"orders_{key}.csv", rows)
        for key, rows in yearly_map.items():
            _write_csv_atomic(folders["yearly"] / f"orders_{key}.csv", rows)

    return {
        "root": folders["root"],
        "daily_count": len(daily_map),
        "monthly_count": len(monthly_map),
        "yearly_count": len(yearly_map),
        "total_orders": total_orders,
    }
