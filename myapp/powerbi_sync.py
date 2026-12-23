"""Real-time Power BI push & analytics feed builder for Fruitables orders."""

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
import json
import logging
import threading
import uuid

from django.conf import settings
from django.db import connections, transaction
from django.db.models import Case, Count, DecimalField, Q, Sum, Value, When
from django.db.models.functions import Coalesce
from django.utils import timezone
import requests

from .models import Order, OrderItem, PowerBIEventLog, WalletTransaction

logger = logging.getLogger(__name__)
_POWERBI_EXECUTOR_LOCK = threading.Lock()
_POWERBI_EXECUTOR = None


def _get_powerbi_executor():
    global _POWERBI_EXECUTOR
    with _POWERBI_EXECUTOR_LOCK:
        if _POWERBI_EXECUTOR is None:
            _POWERBI_EXECUTOR = ThreadPoolExecutor(max_workers=8, thread_name_prefix="powerbi-push")
        return _POWERBI_EXECUTOR

ONLINE_PAYMENT_METHODS = frozenset({
    "online",
    "online (upi)",
    "card",
    "net banking",
    "pay later",
})


def _pending_online_draft_q():
    return Q(payment_status__iexact="Pending") & (
        Q(payment_method__iexact="Online")
        | Q(payment_method__iexact="Online (UPI)")
        | Q(payment_method__iexact="Card")
        | Q(payment_method__iexact="Net Banking")
        | Q(payment_method__iexact="Pay Later")
    )


def _to_local_iso(dt):
    if not dt:
        return None
    if timezone.is_aware(dt):
        dt = timezone.localtime(dt)
    return dt.isoformat()


def _is_unpaid_online_draft_values(payment_method, payment_status):
    method = (payment_method or "").strip().lower()
    status = (payment_status or "").strip().lower()
    return method in ONLINE_PAYMENT_METHODS and status == "pending"


def _is_unpaid_online_draft(order):
    return _is_unpaid_online_draft_values(order.payment_method, order.payment_status)


def _format_customer_label(order):
    first = (order.first_name or "").strip()
    last = (order.last_name or "").strip()
    if first and last:
        return f"{first} {last[0]}."
    return first or "Customer"


def build_order_analytics_row(order):
    """Return a clean tabular dict representing an Order for Power BI & Live Admin Dashboard."""
    items = list(order.items.all())
    item_summary = ", ".join(
        f"{it.product_name} ({it.variant_label or '1 kg'}) x{it.quantity}"
        for it in items
    )
    total_items_qty = sum(int(it.quantity or 0) for it in items)

    is_cancelled = 1 if (order.order_status == "Cancelled" or order.payment_status == "Cancelled") else 0
    is_delivered = 1 if (not is_cancelled and order.order_status == "Delivered") else 0
    is_pending_draft = 1 if (not is_cancelled and _is_unpaid_online_draft(order)) else 0
    is_active = 1 if (not is_cancelled and not is_delivered and not is_pending_draft) else 0

    total_amt = float(Decimal(str(order.total_amount or 0)))
    wallet_amt = float(Decimal(str(order.wallet_used or 0)))
    discount_amt = float(Decimal(str(order.discount_amount or 0)))
    tip_amt = float(Decimal(str(order.delivery_tip or 0)))
    bank_refund_amt = float(order.bank_refundable_amount) if (is_cancelled and order.refund_deadline) else 0.0
    wallet_refund_amt = total_amt if (is_cancelled and "wallet" in (order.refund_status or "").lower() and "no refund" not in (order.refund_status or "").lower()) else (wallet_amt if is_cancelled else 0.0)
    net_revenue = 0.0 if (is_cancelled or is_pending_draft) else total_amt

    return {
        "order_id": order.id,
        "customer_name": _format_customer_label(order),
        "city": (order.city or "").strip(),
        "country": (order.country or "").strip(),
        "order_status": order.order_status,
        "payment_method": order.payment_method,
        "payment_status": order.payment_status or "Pending",
        "total_amount": round(total_amt, 2),
        "discount_amount": round(discount_amt, 2),
        "delivery_tip": round(tip_amt, 2),
        "wallet_used": round(wallet_amt, 2),
        "bank_refundable_amount": round(bank_refund_amt, 2),
        "wallet_refund_amount": round(wallet_refund_amt, 2),
        "net_revenue": round(net_revenue, 2),
        "is_cancelled": is_cancelled,
        "is_delivered": is_delivered,
        "is_active": is_active,
        "is_pending_unpaid": is_pending_draft,
        "delivery_type": order.delivery_type,
        "delivery_slot": order.delivery_slot,
        "coupon_code": order.coupon_code or "",
        "refund_status": order.refund_status or "",
        "cancellation_reason": order.cancellation_reason or "",
        "item_summary": item_summary or f"Order #{order.id}",
        "total_items_qty": total_items_qty,
        "created_at": _to_local_iso(order.created_at),
        "cancelled_at": _to_local_iso(order.cancelled_at),
    }


def build_order_item_analytics_rows(items_qs):
    """Return flat tabular dicts for Power BI OrderItems analysis."""
    rows = []
    for item in items_qs:
        order = item.order
        is_cancelled = 1 if (order.order_status == "Cancelled" or order.payment_status == "Cancelled") else 0
        cat_name = ""
        if item.product and item.product.category:
            cat_name = item.product.category.name
        rows.append({
            "order_item_id": item.id,
            "order_id": order.id,
            "order_status": order.order_status,
            "payment_method": order.payment_method,
            "payment_status": order.payment_status or "Pending",
            "is_cancelled": is_cancelled,
            "city": (order.city or "").strip(),
            "category_name": cat_name or "Fresh Produce",
            "product_name": item.product_name,
            "variant_label": item.variant_label or "1 kg",
            "quantity": int(item.quantity or 0),
            "unit_price": round(float(item.product_price or 0), 2),
            "total_price": round(float(item.total_price or 0), 2),
            "purchased_at": _to_local_iso(item.purchased_at),
        })
    return rows


def build_powerbi_summary_payload(sync_progress_fn=None):
    """Aggregate real-time order, cancellation, revenue, and event stream metrics via fast SQL queries."""
    draft_q = _pending_online_draft_q()

    if sync_progress_fn is not None:
        in_transit_qs = (
            Order.objects.exclude(order_status__in=("Delivered", "Cancelled"))
            .exclude(payment_status__iexact="Cancelled")
            .exclude(draft_q)
            .order_by("-created_at", "-id")[:200]
        )
        for ord_obj in in_transit_qs:
            sync_progress_fn(ord_obj)

    finalized_qs = Order.objects.exclude(draft_q)
    total_all = Order.objects.count()

    cancelled_q = Q(order_status="Cancelled") | Q(payment_status="Cancelled")
    delivered_q = Q(order_status="Delivered") & ~cancelled_q

    agg = finalized_qs.aggregate(
        total_orders=Count("id"),
        cancelled_orders=Count("id", filter=cancelled_q),
        delivered_orders=Count("id", filter=delivered_q),
        gross_revenue=Coalesce(Sum("total_amount"), Value(Decimal("0.00")), output_field=DecimalField()),
        cancelled_amount=Coalesce(Sum("total_amount", filter=cancelled_q), Value(Decimal("0.00")), output_field=DecimalField()),
        net_revenue=Coalesce(Sum("total_amount", filter=~cancelled_q), Value(Decimal("0.00")), output_field=DecimalField()),
    )

    total_orders = int(agg["total_orders"] or 0)
    cancelled_orders = int(agg["cancelled_orders"] or 0)
    delivered_orders = int(agg["delivered_orders"] or 0)
    active_orders = max(0, total_orders - cancelled_orders - delivered_orders)
    cancellation_rate_pct = round((cancelled_orders / total_orders) * 100, 1) if total_orders else 0.0

    gross_revenue = round(float(agg["gross_revenue"] or 0), 2)
    cancelled_amount = round(float(agg["cancelled_amount"] or 0), 2)
    net_revenue = round(float(agg["net_revenue"] or 0), 2)

    pending_bank_rows = finalized_qs.filter(cancelled_q, refund_deadline__isnull=False).values_list("total_amount", "wallet_used")
    total_bank_refund_pending = round(
        sum(max(0.0, float(Decimal(str(tot or 0)) - Decimal(str(wal or 0)))) for tot, wal in pending_bank_rows),
        2,
    )
    total_wallet_refunded = round(
        float(
            WalletTransaction.objects.filter(
                tx_type="CREDIT",
                description__icontains="refund",
            ).aggregate(total=Sum("amount"))["total"]
            or 0
        ),
        2,
    )

    payment_breakdown = {}
    pm_rows = finalized_qs.values("payment_method").annotate(
        cnt=Count("id"),
        net_rev=Coalesce(
            Sum(
                Case(
                    When(~cancelled_q, then="total_amount"),
                    default=Value(Decimal("0.00")),
                    output_field=DecimalField(),
                )
            ),
            Value(Decimal("0.00")),
            output_field=DecimalField(),
        ),
    )
    for row in pm_rows:
        pm = row["payment_method"] or "Other"
        bucket_pm = payment_breakdown.setdefault(pm, {"count": 0, "net_revenue": 0.0})
        bucket_pm["count"] += int(row["cnt"] or 0)
        bucket_pm["net_revenue"] = round(bucket_pm["net_revenue"] + float(row["net_rev"] or 0), 2)

    status_breakdown = {}
    st_rows = finalized_qs.values("order_status", "payment_status").annotate(cnt=Count("id"))
    for row in st_rows:
        is_c = (row["order_status"] == "Cancelled") or (row["payment_status"] == "Cancelled")
        st = "Cancelled" if is_c else (row["order_status"] or "Packing")
        status_breakdown[st] = status_breakdown.get(st, 0) + int(row["cnt"] or 0)

    hourly_buckets = {}
    recent_timeline_rows = finalized_qs.order_by("-created_at", "-id").values_list(
        "created_at", "order_status", "payment_status"
    )[:500]
    for created_at, ord_st, pay_st in recent_timeline_rows:
        iso_ts = _to_local_iso(created_at)
        if not iso_ts:
            continue
        day_hour = iso_ts[:13].replace("T", " ") + ":00"
        hb = hourly_buckets.setdefault(day_hour, {"slot": day_hour, "orders": 0, "cancelled": 0})
        hb["orders"] += 1
        if ord_st == "Cancelled" or pay_st == "Cancelled":
            hb["cancelled"] += 1

    timeline = [hourly_buckets[k] for k in sorted(hourly_buckets.keys())[-12:]]
    recent_orders = [
        build_order_analytics_row(o)
        for o in finalized_qs.prefetch_related("items").order_by("-created_at", "-id")[:15]
    ]
    recent_cancellations = [
        build_order_analytics_row(o)
        for o in finalized_qs.filter(cancelled_q).prefetch_related("items").order_by("-created_at", "-id")[:10]
    ]

    events = list(PowerBIEventLog.objects.order_by("-created_at", "-id")[:15])
    recent_events = [
        {
            "event_id": ev.event_id,
            "order_id": ev.order_ref_id,
            "event_type": ev.event_type,
            "delivery_status": ev.delivery_status,
            "http_status": ev.http_status,
            "error_message": ev.error_message,
            "created_at": _to_local_iso(ev.created_at),
        }
        for ev in events
    ]

    push_url = (getattr(settings, "POWERBI_PUSH_URL", "") or "").strip()
    push_enabled = bool(getattr(settings, "POWERBI_PUSH_ENABLED", False) and push_url)

    return {
        "generated_at": _to_local_iso(timezone.now()),
        "powerbi_push_configured": push_enabled,
        "pending_online_drafts": max(0, total_all - total_orders),
        "total_orders": total_orders,
        "active_orders": active_orders,
        "delivered_orders": delivered_orders,
        "cancelled_orders": cancelled_orders,
        "cancellation_rate_pct": cancellation_rate_pct,
        "gross_revenue": gross_revenue,
        "cancelled_amount": cancelled_amount,
        "net_revenue": net_revenue,
        "total_wallet_refunded": total_wallet_refunded,
        "total_bank_refund_pending": total_bank_refund_pending,
        "payment_breakdown": payment_breakdown,
        "status_breakdown": status_breakdown,
        "timeline": timeline,
        "recent_orders": recent_orders,
        "recent_cancellations": recent_cancellations,
        "recent_events": recent_events,
    }


def build_event_payload(order, event_type, event_id=None):
    row = build_order_analytics_row(order)
    row["event_id"] = event_id or uuid.uuid4().hex
    row["event_type"] = event_type
    row["event_timestamp"] = _to_local_iso(timezone.now())
    return row


def _post_event_http(log_id, push_url, payload, timeout=3):
    delivery_status = "FAILED"
    http_status = None
    error_message = ""
    try:
        resp = requests.post(push_url, json=[payload], timeout=timeout)
        http_status = resp.status_code
        if 200 <= resp.status_code < 300:
            delivery_status = "SENT"
        else:
            error_message = f"HTTP {resp.status_code}: {resp.text[:180]}"
    except Exception as exc:
        error_message = str(exc)[:240]
        logger.warning("Power BI push failed for log %s: %s", log_id, error_message)
    finally:
        try:
            PowerBIEventLog.objects.filter(id=log_id).update(
                delivery_status=delivery_status,
                http_status=http_status,
                error_message=error_message,
            )
        except Exception as db_exc:
            logger.warning("Failed updating PowerBIEventLog %s: %s", log_id, db_exc)
        if threading.current_thread() is not threading.main_thread():
            connections.close_all()


def dispatch_order_event_now(order_id, event_type, timeout=3):
    """Persist an analytics event log and asynchronously/synchronously POST it to Power BI if enabled."""
    try:
        order = Order.objects.prefetch_related("items").filter(id=order_id).first()
        if not order:
            return None

        event_id = uuid.uuid4().hex
        payload = build_event_payload(order, event_type, event_id=event_id)
        push_url = (getattr(settings, "POWERBI_PUSH_URL", "") or "").strip()
        push_enabled = bool(getattr(settings, "POWERBI_PUSH_ENABLED", False) and push_url.startswith(("http://", "https://")))

        log_obj = PowerBIEventLog.objects.create(
            event_id=event_id,
            order=order,
            order_ref_id=order.id,
            event_type=event_type,
            delivery_status="QUEUED" if push_enabled else "LOCAL_ONLY",
            payload_json=json.dumps(payload, default=str),
        )

        if push_enabled:
            async_push = getattr(settings, "POWERBI_ASYNC_PUSH", True)
            if async_push:
                _get_powerbi_executor().submit(_post_event_http, log_obj.id, push_url, payload, timeout)
            else:
                _post_event_http(log_obj.id, push_url, payload, timeout=timeout)

        return log_obj
    except Exception as exc:
        logger.warning("Power BI event emission error for order %s (%s): %s", order_id, event_type, exc)
        return None


def schedule_powerbi_order_event(order_id, event_type):
    """Schedule live Power BI push strictly after DB transaction commits."""
    if not order_id:
        return
    transaction.on_commit(lambda oid=order_id, ev=event_type: dispatch_order_event_now(oid, ev))
