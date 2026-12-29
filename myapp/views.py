from datetime import timedelta
from decimal import Decimal, InvalidOperation
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import time

logger = logging.getLogger(__name__)

from django.conf import settings
from django.core.cache import cache
from django.contrib import messages
from django.contrib.auth.hashers import check_password, make_password
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.core.paginator import Paginator
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.db.models import Avg, Case, Count, F, IntegerField, Q, Sum, Value, When
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST
from PIL import Image, UnidentifiedImageError

from .models import (
    BotFAQ,
    BotQuestionLog,
    Cart,
    CartItem,
    Category,
    Colour_fillter,
    ContactMessage,
    Coupon,
    NewsletterSubscriber,
    Order,
    OrderItem,
    ProductVariant,
    Review,
    SavedAddress,
    Testimonial,
    WalletTransaction,
    Wishlist,
    app_user,
    new_products,
    size_fillter,
)
from .concurrency import QueueBusyError, admit_checkout, busy_json_response, run_with_db_retry
from .fruity_bot import process_fruity_message
from .pdf_invoice import generate_order_invoice_pdf
from .powerbi_sync import (
    ONLINE_PAYMENT_METHODS,
    _is_unpaid_online_draft,
    _pending_online_draft_q,
    build_order_analytics_row,
    build_order_item_analytics_rows,
    build_powerbi_summary_payload,
    schedule_powerbi_order_event,
)


# ---------------------------------------------------------------------------
# Input Validation & Security Helpers
# ---------------------------------------------------------------------------

def _parse_positive_int(raw):
    try:
        val = int(str(raw).strip())
        return val if val > 0 else None
    except (ValueError, TypeError, AttributeError):
        return None


def _parse_decimal(raw):
    if raw is None or str(raw).strip() == "":
        return None
    try:
        val = Decimal(str(raw).strip())
        return val if val.is_finite() else None
    except (InvalidOperation, ValueError, TypeError):
        return None


def _is_valid_email(email):
    try:
        validate_email(email)
        return True
    except ValidationError:
        return False


def _is_valid_phone(phone):
    digits = re.sub(r"[\s\-\+\(\)]", "", (phone or "").strip())
    return digits.isdigit() and 10 <= len(digits) <= 15


ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
MAX_PROFILE_IMAGE_BYTES = 5 * 1024 * 1024  # 5 MB


def _validate_uploaded_image(uploaded_file):
    if not uploaded_file:
        return None
    if uploaded_file.size > MAX_PROFILE_IMAGE_BYTES:
        return "Profile picture must be 5 MB or smaller."
    ext = os.path.splitext(uploaded_file.name or "")[1].lower()
    if ext not in ALLOWED_IMAGE_EXTENSIONS:
        return "Profile picture must be JPG, PNG, WEBP, or GIF."
    try:
        img = Image.open(uploaded_file)
        img.verify()
        uploaded_file.seek(0)
    except (UnidentifiedImageError, OSError, SyntaxError):
        return "Uploaded file is not a valid image."
    return None


def _restore_order_stock_and_wallet(order, user_id, locked_user=None):
    """Inside transaction.atomic(): lock & restore stock and wallet_used for an unpaid/cancelled order."""
    product_ids = sorted({item.product_id for item in order.items.all() if item.product_id})
    if product_ids:
        locked_prods = {
            p.id: p
            for p in new_products.objects.select_for_update().filter(id__in=product_ids).order_by("id")
        }
        for item in order.items.all():
            prod = locked_prods.get(item.product_id)
            if prod:
                cap = prod.max_stock or 500
                prod.stock_qty = min(cap, prod.stock_qty + item.quantity)
                prod.save(update_fields=["stock_qty"])

    if order.wallet_used and order.wallet_used > 0:
        user = locked_user or app_user.objects.select_for_update().get(id=user_id)
        user.wallet_balance += order.wallet_used
        user.save(update_fields=["wallet_balance"])
        WalletTransaction.objects.create(
            user=user,
            amount=order.wallet_used,
            tx_type="CREDIT",
            description=f"Restored wallet from cancelled unpaid Order #{order.id}",
        )


# ---------------------------------------------------------------------------
# Internal Cart, Variant & Stock Helpers
# ---------------------------------------------------------------------------

def _get_or_create_user_cart(user_id):
    user = get_object_or_404(app_user, id=user_id)
    cart = Cart.objects.filter(user=user).first()
    if cart is None:
        cart, _ = Cart.objects.get_or_create(user=user)
    return cart


def _resolve_variant_and_price(product, variant_label=None, variant_id=None):
    """Resolve chosen weight variant label and unit price for a product."""
    prefetched = (
        list(product._prefetched_objects_cache["variants"])
        if hasattr(product, "_prefetched_objects_cache") and "variants" in product._prefetched_objects_cache
        else None
    )

    vid = _parse_positive_int(variant_id)
    if vid:
        pv = (
            next((v for v in prefetched if v.id == vid), None)
            if prefetched is not None
            else ProductVariant.objects.filter(id=vid, product=product).first()
        )
        if pv:
            return pv.label, Decimal(str(pv.price))

    if variant_label:
        cleaned = variant_label.strip().lower()
        pv = (
            next((v for v in prefetched if (v.label or "").strip().lower() == cleaned), None)
            if prefetched is not None
            else ProductVariant.objects.filter(product=product, label__iexact=variant_label.strip()).first()
        )
        if pv:
            return pv.label, Decimal(str(pv.price))
        # Match fallback labels if no DB ProductVariant exists yet
        candidates = prefetched if prefetched else product.get_variants_list()
        for v in candidates:
            v_lbl = v.label if hasattr(v, "label") else v["label"]
            v_prc = v.price if hasattr(v, "price") else v["price"]
            if v_lbl.lower() == cleaned:
                return v_lbl, Decimal(str(v_prc))

    default_pv = (
        next((v for v in prefetched if v.is_default), None)
        if prefetched is not None
        else ProductVariant.objects.filter(product=product, is_default=True).first()
    )
    if default_pv:
        return default_pv.label, Decimal(str(default_pv.price))

    return product.display_pack_weight, Decimal(str(product.products_price))


def _build_cart_map(cart, db_items=None):
    cart_map = {}
    items = db_items if db_items is not None else cart.items.all()
    for ci in items:
        lbl = (ci.variant_label or "").strip()
        key = f"{ci.product_id}__{lbl.lower()}"
        cart_map[key] = {
            "item_id": ci.id,
            "product_id": ci.product_id,
            "variant_label": lbl,
            "quantity": ci.quantity,
        }
    return cart_map


def _sync_session_from_db(request, user_id, cart, db_items=None):
    cart_items_qs = list(db_items) if db_items is not None else list(cart.items.select_related("product").all())
    session_cart = {}
    for item in cart_items_qs:
        key = f"{item.product_id}__{item.variant_label}" if item.variant_label else str(item.product_id)
        session_cart[key] = {
            "product_id": item.product_id,
            "variant_label": item.variant_label,
            "name": item.product.products_name,
            "price": float(item.effective_price),
            "image": item.product.products_image.url if item.product.products_image else "",
            "quantity": item.quantity,
        }
    request.session[f"cart_{user_id}"] = session_cart
    request.session.modified = True
    return cart_items_qs


def _get_user_cart_data(request, user_id, cart=None, db_items=None, skip_session_sync=False):
    """Return (cart_items_list, subtotal, total_qty) from DB CartItem, migrating legacy session cart if needed."""
    if cart is None:
        cart = _get_or_create_user_cart(user_id)
    if db_items is None:
        db_items = list(cart.items.select_related("product").prefetch_related("product__variants").all())

    if not db_items:
        legacy_cart = request.session.get(f"cart_{user_id}", {})
        if legacy_cart:
            for pid_str, data in legacy_cart.items():
                raw_pid = str(data.get("product_id") or pid_str.split("__")[0])
                if raw_pid.isdigit():
                    product = new_products.objects.filter(id=int(raw_pid)).first()
                    if product and product.stock_qty > 0:
                        qty = max(
                            1,
                            min(
                                int(data.get("quantity", 1)),
                                product.stock_qty,
                                new_products.MAX_PER_ORDER,
                            ),
                        )
                        v_lbl = data.get("variant_label", "")
                        lbl, unit_price = _resolve_variant_and_price(product, variant_label=v_lbl)
                        existing_ci = CartItem.objects.filter(
                            cart=cart, product=product, variant_label=lbl
                        ).first()
                        if not existing_ci:
                            CartItem.objects.create(
                                cart=cart,
                                product=product,
                                variant_label=lbl,
                                quantity=qty,
                                unit_price=unit_price,
                            )
            db_items = list(cart.items.select_related("product").prefetch_related("product__variants").all())

    # Keep cached CartItem prices synchronized with current catalog / variant prices
    for item in db_items:
        resolved_lbl, live_price = _resolve_variant_and_price(
            item.product, variant_label=item.variant_label
        )
        if item.unit_price != live_price or (not item.variant_label and resolved_lbl):
            item.unit_price = live_price
            if not item.variant_label and resolved_lbl:
                item.variant_label = resolved_lbl
            item.save(update_fields=["unit_price", "variant_label"])

    if not skip_session_sync:
        _sync_session_from_db(request, user_id, cart, db_items=db_items)

    cart_items = []
    subtotal = 0.0
    total_qty = 0

    qty_totals_by_product = {}
    for item in db_items:
        qty_totals_by_product[item.product_id] = qty_totals_by_product.get(item.product_id, 0) + item.quantity

    for item in db_items:
        price = float(item.effective_price)
        total = round(price * item.quantity, 2)
        subtotal += total
        total_qty += item.quantity
        stock_qty = item.product.stock_qty
        combined_qty = qty_totals_by_product.get(item.product_id, item.quantity)
        if stock_qty <= 0:
            stock_issue = "Sold Out"
        elif combined_qty > stock_qty:
            stock_issue = f"Only {stock_qty} left in stock"
        else:
            stock_issue = ""
        cart_items.append({
            "cart_item_id": item.id,
            "id": str(item.product_id),
            "product": item.product,
            "name": item.product.products_name,
            "variant_label": item.variant_label or item.product.display_pack_weight,
            "price": price,
            "image": item.product.products_image.url if item.product.products_image else "",
            "quantity": item.quantity,
            "total": total,
            "stock_qty": stock_qty,
            "stock_issue": stock_issue,
        })

    return cart_items, round(subtotal, 2), total_qty


def _is_ajax(request):
    return request.headers.get("X-Requested-With") == "XMLHttpRequest"


def _add_product_to_cart_db(request, user_id, product, quantity=1, variant_label="", unit_price=None):
    with transaction.atomic():
        app_user.objects.select_for_update().get(id=user_id)
        product = new_products.objects.select_for_update().get(id=product.id)
        if product.stock_qty <= 0:
            return None, f"{product.products_name} is Sold Out!"

        cart = _get_or_create_user_cart(user_id)
        variant_label, unit_price = _resolve_variant_and_price(
            product, variant_label=variant_label
        ) if (not variant_label or unit_price is None) else (variant_label, unit_price)

        # Enforce per-order cap of 25 units per product AND total available stock
        existing_total_for_product = sum(
            ci.quantity for ci in CartItem.objects.filter(cart=cart, product=product)
        )
        if existing_total_for_product + quantity > new_products.MAX_PER_ORDER:
            remaining_cap = max(0, new_products.MAX_PER_ORDER - existing_total_for_product)
            return None, (
                f"Maximum {new_products.MAX_PER_ORDER} units of {product.products_name} allowed per order"
                f" ({remaining_cap} more can be added)."
            )

        if existing_total_for_product + quantity > product.stock_qty:
            return None, f"{product.products_name} does not have enough stock available."

        cart_item = CartItem.objects.filter(
            cart=cart,
            product=product,
            variant_label=variant_label,
        ).first()
        if cart_item is None:
            CartItem.objects.create(
                cart=cart,
                product=product,
                variant_label=variant_label,
                quantity=quantity,
                unit_price=unit_price,
            )
        else:
            cart_item.quantity = min(new_products.MAX_PER_ORDER, cart_item.quantity + quantity)
            cart_item.unit_price = unit_price
            cart_item.save()

    db_items = _sync_session_from_db(request, user_id, cart)
    return sum(i.quantity for i in db_items), None


def _clear_user_cart(request, user_id):
    CartItem.objects.filter(cart__user_id=user_id).delete()
    request.session[f"cart_{user_id}"] = {}
    request.session.pop("coupon", None)
    request.session.pop("discount", None)
    request.session.modified = True


# ---------------------------------------------------------------------------
# Auth & User Profile Views
# ---------------------------------------------------------------------------

def register(request):
    error = None
    form_data = {
        "name": "",
        "email": "",
        "phoneno": "",
    }
    if request.method == "POST":
        name = request.POST.get("name", "").strip()
        email = request.POST.get("email", "").strip().lower()
        phoneno = request.POST.get("phoneno", "").strip()
        password = request.POST.get("password", "")
        confirmpassword = request.POST.get("confirmpassword", "")

        form_data = {
            "name": name,
            "email": email,
            "phoneno": phoneno,
        }

        if not name or not email or not phoneno or not password or not confirmpassword:
            error = "All fields are required."
        elif not _is_valid_email(email):
            error = "Please enter a valid email address."
        elif not _is_valid_phone(phoneno):
            error = "Please enter a valid 10-digit mobile phone number."
        elif not password.strip():
            error = "Password cannot be blank or spaces only."
        elif len(password.strip()) < 6:
            error = "Password must be at least 6 characters long."
        elif password != confirmpassword:
            error = "Password and Confirm Password do not match."
        elif app_user.objects.filter(email__iexact=email).exists():
            error = "Email already registered."
        elif app_user.objects.filter(phoneno=phoneno).exists():
            error = "Phone number already registered. Each account must have a unique phone number."
        else:
            app_user.objects.create(
                name=name,
                email=email,
                phoneno=phoneno,
                password=make_password(password),
            )
            return redirect("login")

    return render(request, "register.html", {"error": error, "form_data": form_data})


def login(request):
    error = None
    email_val = ""
    if request.method == "POST":
        email = request.POST.get("email", "").strip().lower()
        password = request.POST.get("password", "")
        email_val = email

        if not email or not password:
            error = "Email and Password are required."
        else:
            user = app_user.objects.filter(email__iexact=email).first()

            if user and check_password(password, user.password):
                request.session["user_id"] = user.id
                request.session["user_name"] = user.name
                _get_user_cart_data(request, user.id)
                return redirect("index")
            else:
                error = "Invalid email or password."
    return render(request, "login.html", {"error": error, "email": email_val})


@require_POST
def logout(request):
    request.session.pop("user_id", None)
    request.session.pop("user_name", None)
    return redirect("index")


def profile(request):
    user_id = request.session.get("user_id")
    if not user_id:
        return redirect("login")
    try:
        user = app_user.objects.get(id=user_id)
    except app_user.DoesNotExist:
        request.session.pop("user_id", None)
        request.session.pop("user_name", None)
        return redirect("login")

    error = None
    success = None
    if request.method == "POST":
        name = request.POST.get("name", "").strip()
        email = request.POST.get("email", "").strip().lower()
        phoneno = request.POST.get("phoneno", "").strip()
        profile_image = request.FILES.get("profile_image")
        img_error = _validate_uploaded_image(profile_image)
        if not name or not email or not phoneno:
            error = "Name, email and phone are required."
        elif not _is_valid_email(email):
            error = "Please enter a valid email address."
        elif not _is_valid_phone(phoneno):
            error = "Please enter a valid 10-digit phone number."
        elif img_error:
            error = img_error
        elif app_user.objects.filter(email__iexact=email).exclude(id=user.id).exists():
            error = "Email already in use."
        elif app_user.objects.filter(phoneno=phoneno).exclude(id=user.id).exists():
            error = "Phone number already in use."
        else:
            user.name = name
            user.email = email
            user.phoneno = phoneno
            photo_skipped = False
            if profile_image:
                if getattr(settings, "IS_VERCEL", False):
                    photo_skipped = True
                else:
                    user.profile_image = profile_image
            try:
                user.save()
            except OSError:
                if profile_image:
                    user.profile_image = None
                    photo_skipped = True
                    user.save(update_fields=["name", "email", "phoneno"])
                else:
                    raise
            request.session["user_name"] = user.name
            success = (
                "Profile updated successfully (photo upload is disabled on serverless demo hosting)."
                if photo_skipped
                else "Profile updated successfully."
            )

    orders, total_orders, total_spent = _get_recent_user_orders(user.id)
    wishlist_items_count = Wishlist.objects.filter(user_id=user.id).count()
    wallet_transactions = WalletTransaction.objects.filter(user=user).order_by("-created_at")[:4]

    return render(
        request,
        "profile.html",
        {
            "user": user,
            "error": error,
            "success": success,
            "orders": orders,
            "total_orders": total_orders,
            "hidden_orders_count": max(0, total_orders - len(orders)),
            "total_spent": total_spent,
            "wishlist_items_count": wishlist_items_count,
            "wallet_transactions": wallet_transactions,
        },
    )


def forgot_password(request):
    context = {}

    if request.method == "POST":

        if "send_otp" in request.POST:
            email = request.POST.get("email", "").strip().lower()
            context["email"] = email

            if not email:
                context["error"] = "Email is required"
                return render(request, "forgot_password.html", context)

            user = app_user.objects.filter(email__iexact=email).first()

            if not user:
                context["error"] = "Email not registered"
                return render(request, "forgot_password.html", context)

            otp = secrets.randbelow(900000) + 100000

            try:
                send_mail(
                    "Fruitables Password Reset OTP",
                    f"Hello {user.name or 'User'},\n\nYour OTP for resetting your Fruitables password is: {otp}\nThis OTP is valid for 5 minutes.",
                    settings.DEFAULT_FROM_EMAIL,
                    [email],
                    fail_silently=False,
                )
            except Exception as exc:
                logger.warning("Could not send OTP email: %s", exc)
                if settings.DEBUG:
                    context["error"] = f"Could not send OTP email ({exc}). Please verify email settings."
                else:
                    context["error"] = "Could not send OTP email right now. Please try again later or contact support."
                return render(request, "forgot_password.html", context)

            request.session["reset_user_id"] = user.id
            request.session["reset_email"] = user.email
            request.session["reset_otp"] = str(otp)
            request.session["otp_time"] = time.time()
            request.session["otp_attempts"] = 0

            context["message"] = f"OTP sent to {email}. Please check your inbox."
            context["otp_sent"] = True
            return render(request, "forgot_password.html", context)

        if "verify_otp" in request.POST:
            entered_otp = request.POST.get("otp", "").strip()
            password = request.POST.get("password", "")
            confirm_password = request.POST.get("confirm_password", "")

            user_id = request.session.get("reset_user_id")
            session_otp = request.session.get("reset_otp")
            otp_time = request.session.get("otp_time")
            attempts = int(request.session.get("otp_attempts", 0))
            context["email"] = request.session.get("reset_email", "")

            if not (user_id and session_otp and otp_time):
                context["error"] = "Session expired. Please request OTP again."
                return render(request, "forgot_password.html", context)

            if time.time() - otp_time > 300:
                for key in ("reset_user_id", "reset_otp", "otp_time", "reset_email", "otp_attempts"):
                    request.session.pop(key, None)
                context["error"] = "OTP expired. Please request a new OTP."
                return render(request, "forgot_password.html", context)

            if attempts >= 5:
                for key in ("reset_user_id", "reset_otp", "otp_time", "reset_email", "otp_attempts"):
                    request.session.pop(key, None)
                context["error"] = "Too many invalid OTP attempts. Please request a new OTP."
                return render(request, "forgot_password.html", context)

            if entered_otp != session_otp:
                request.session["otp_attempts"] = attempts + 1
                context["error"] = f"Invalid OTP ({4 - attempts} attempt(s) remaining)"
                context["otp_sent"] = True
                return render(request, "forgot_password.html", context)

            if not password.strip():
                context["error"] = "Password cannot be blank or spaces only."
                context["otp_sent"] = True
                return render(request, "forgot_password.html", context)

            if len(password.strip()) < 6:
                context["error"] = "Password must be at least 6 characters long."
                context["otp_sent"] = True
                return render(request, "forgot_password.html", context)

            if not password or password != confirm_password:
                context["error"] = "Passwords do not match"
                context["otp_sent"] = True
                return render(request, "forgot_password.html", context)

            user = get_object_or_404(app_user, id=user_id)
            user.password = make_password(password)
            user.save()

            for key in ("reset_user_id", "reset_otp", "otp_time", "reset_email", "otp_attempts"):
                request.session.pop(key, None)

            context["message"] = "Password reset successful. You can login now."
            context["reset_success"] = True
            return render(request, "forgot_password.html", context)

    return render(request, "forgot_password.html", context)


# ---------------------------------------------------------------------------
# Storefront Views
# ---------------------------------------------------------------------------

def _get_live_home_stats():
    banner_product = (
        new_products.objects.filter(products_name__iexact="Apple").first()
        or new_products.objects.first()
    )
    if banner_product:
        price_val = float(banner_product.products_price)
        banner_price = str(int(price_val)) if price_val.is_integer() else f"{price_val:.2f}"
    else:
        banner_price = "350"

    placed_orders = Order.objects.exclude(payment_status__iexact="Pending")
    total_orders = placed_orders.count()
    cancelled_orders = placed_orders.filter(
        Q(payment_status__iexact="Cancelled") | Q(order_status__iexact="Cancelled")
    ).count()
    satisfied_customers = max(0, total_orders - cancelled_orders)
    quality_of_service = round((satisfied_customers / total_orders) * 100) if total_orders > 0 else 100
    quality_certificates = Category.objects.count()
    available_products = new_products.objects.filter(stock_qty__gt=0).count()

    return {
        "banner_product": banner_product,
        "banner_price": banner_price,
        "satisfied_customers": satisfied_customers,
        "quality_of_service": quality_of_service,
        "quality_certificates": quality_certificates,
        "available_products": available_products,
    }


def _build_testimonials_context(page_num=1, per_page=12, rating_filter=None, query=""):
    """Build featured carousel slice + paginated full directory context from Testimonial table."""
    base_qs = Testimonial.objects.filter(is_active=True).order_by("sort_order", "id")
    total_count = base_qs.count()
    five_star_count = base_qs.filter(rating=5).count()
    four_star_count = base_qs.filter(rating=4).count()
    avg_val = base_qs.aggregate(avg=Avg("rating")).get("avg") or 4.9
    avg_rating = f"{float(avg_val):.1f}"

    featured = list(base_qs.filter(is_featured=True)[:30])
    if not featured:
        featured = list(base_qs[:30])

    filtered_qs = base_qs
    if rating_filter in (4, 5):
        filtered_qs = filtered_qs.filter(rating=rating_filter)
    q = (query or "").strip()
    if q:
        filtered_qs = filtered_qs.filter(
            Q(customer_name__icontains=q)
            | Q(role_location__icontains=q)
            | Q(quote__icontains=q)
            | Q(product_tag__icontains=q)
        )

    paginator = Paginator(filtered_qs, per_page)
    page_obj = paginator.get_page(page_num)
    return {
        "testimonials_featured": featured,
        "testimonials_page": page_obj,
        "total_testimonials": total_count,
        "five_star_count": five_star_count,
        "four_star_count": four_star_count,
        "avg_rating": avg_rating,
    }


def _get_catalog_cache_ver():
    ver = cache.get("fruitables_catalog_ver")
    if ver is None:
        ver = 1
        cache.set("fruitables_catalog_ver", ver, timeout=None)
    return ver


def _bump_catalog_cache(product_id=None):
    try:
        cache.incr("fruitables_catalog_ver")
    except Exception:
        cur = cache.get("fruitables_catalog_ver") or 1
        cache.set("fruitables_catalog_ver", int(cur) + 1, timeout=None)
    cache.delete("fruitables_shop_facets_v1")
    cache.delete("fruitables_live_home_stats_v1")


@receiver([post_save, post_delete], sender=new_products)
def _on_product_changed(sender, instance, **kwargs):
    _bump_catalog_cache(getattr(instance, "id", None))


@receiver([post_save, post_delete], sender=Category)
@receiver([post_save, post_delete], sender=Colour_fillter)
@receiver([post_save, post_delete], sender=size_fillter)
def _on_facet_changed(sender, **kwargs):
    _bump_catalog_cache()


@receiver([post_save, post_delete], sender=ProductVariant)
def _on_variant_changed(sender, instance, **kwargs):
    _bump_catalog_cache(getattr(instance, "product_id", None))


@receiver([post_save, post_delete], sender=Order)
def _on_order_changed(sender, **kwargs):
    cache.delete("fruitables_live_home_stats_v1")
    try:
        cache.incr("fruitables_catalog_ver")
    except Exception:
        cur = cache.get("fruitables_catalog_ver") or 1
        cache.set("fruitables_catalog_ver", int(cur) + 1, timeout=None)


def index(request):
    category_id = _parse_positive_int(request.GET.get("category"))
    user_id = request.session.get("user_id")

    if user_id:
        wishlist_ids = list(
            Wishlist.objects.filter(user_id=user_id).values_list("product_id", flat=True)
        )
    else:
        wishlist_ids = []

    ver = _get_catalog_cache_ver()
    cache_key = f"fruitables_home_public_v{ver}_{category_id or 'all'}"
    public_ctx = cache.get(cache_key)
    if public_ctx is None:
        if category_id:
            pid = list(
                new_products.objects.filter(category_id=category_id)
                .prefetch_related("variants", "category", "reviews")
                .order_by("-is_featured", "-is_trending", "-is_bestseller", "id")[:16]
            )
        else:
            pid = list(
                new_products.objects.all()
                .prefetch_related("variants", "category", "reviews")
                .order_by("-is_featured", "-is_trending", "-is_bestseller", "id")[:16]
            )

        cid = list(Category.objects.all())
        product_veg = list(
            new_products.objects.filter(category__name__icontains="Vegetable")
            .prefetch_related("variants", "category", "reviews")
            .order_by("-is_bestseller", "-is_trending", "id")[:12]
        )

        live = _get_cached_live_home_stats()
        banner_product = live["banner_product"]

        bestseller_names = ["avocado", "figs", "broccoli", "cauliflower", "beets", "dragon fruit"]
        classic_q = Q()
        for b_name in bestseller_names:
            classic_q |= Q(products_name__iexact=b_name)
        bestsellers_list = list(
            new_products.objects.filter(Q(is_bestseller=True) | classic_q)
            .prefetch_related("variants", "category", "reviews")
            .order_by("-is_bestseller", "-is_trending", "id")[:24]
        )
        bestsellers_by_name = {p.products_name.lower(): p for p in bestsellers_list}
        bestseller_products = []
        seen_bs_ids = set()
        for name in bestseller_names:
            prod = bestsellers_by_name.get(name)
            if prod and prod.id not in seen_bs_ids:
                bestseller_products.append(prod)
                seen_bs_ids.add(prod.id)
        for prod in bestsellers_list:
            if len(bestseller_products) >= 6:
                break
            if prod.id not in seen_bs_ids:
                bestseller_products.append(prod)
                seen_bs_ids.add(prod.id)

        public_ctx = {
            "pid": pid,
            "cid": cid,
            "product_veg": product_veg,
            "banner_product": banner_product,
            "bestseller_products": bestseller_products,
            "live_stats": live,
        }
        public_ctx.update(_build_testimonials_context())
        cache.set(cache_key, public_ctx, timeout=45)

    ctx = {**public_ctx, "wishlist_ids": wishlist_ids}
    return render(request, "index.html", ctx)


def _get_cached_live_home_stats():
    cached = cache.get("fruitables_live_home_stats_v1")
    if cached is not None:
        return cached
    live = _get_live_home_stats()
    cache.set("fruitables_live_home_stats_v1", live, timeout=30)
    return live


def live_stats(request):
    live = _get_cached_live_home_stats()
    resp = JsonResponse({
        "banner_price": live["banner_price"],
        "satisfied_customers": live["satisfied_customers"],
        "quality_of_service": live["quality_of_service"],
        "quality_certificates": live["quality_certificates"],
        "available_products": live["available_products"],
    })
    resp["Cache-Control"] = "public, max-age=15, s-maxage=30, stale-while-revalidate=60"
    return resp


def _get_cached_shop_facets():
    facets = cache.get("fruitables_shop_facets_v1")
    if facets is not None:
        return facets
    cid = list(Category.objects.annotate(Count=Count("new_products")))
    colour_id = list(Colour_fillter.objects.annotate(Count=Count("new_products")))
    size_id = list(size_fillter.objects.all())
    featured_names = ["apple", "kiwi", "broccoli"]
    feat_q = Q(is_featured=True)
    for fn in featured_names:
        feat_q |= Q(products_name__iexact=fn)
    featured_qs = list(new_products.objects.filter(feat_q).order_by("-is_featured", "id")[:10])
    featured_map = {p.products_name.lower(): p for p in featured_qs}
    featured_products = [featured_map[n] for n in featured_names if n in featured_map]
    for fp in featured_qs:
        if len(featured_products) >= 3:
            break
        if fp not in featured_products:
            featured_products.append(fp)
    if not featured_products:
        featured_products = list(new_products.objects.order_by("id")[:3])
    facets = {
        "cid": cid,
        "colour_id": colour_id,
        "size_id": size_id,
        "featured_products": featured_products,
    }
    cache.set("fruitables_shop_facets_v1", facets, timeout=180)
    return facets


def _render_shop_listing(request, pid, extra_context=None):
    user_id = request.session.get("user_id")
    if user_id:
        wishlist_ids = list(
            Wishlist.objects.filter(user_id=user_id).values_list("product_id", flat=True)
        )
    else:
        wishlist_ids = []

    facets = _get_cached_shop_facets()
    cid = facets["cid"]
    colour_id = facets["colour_id"]
    size_id = facets["size_id"]
    featured_products = facets["featured_products"]

    sort_by = request.GET.get("sort", "trending")
    price_range = request.GET.get("price_range", "")
    season_filter = request.GET.get("season", "")
    trending_filter = request.GET.get("trending", "")
    bestseller_filter = request.GET.get("bestseller", "")
    in_stock = request.GET.get("in_stock", "")
    raw_min = request.GET.get("min_price")
    raw_max = request.GET.get("max_price")
    min_dec = _parse_decimal(raw_min)
    max_dec = _parse_decimal(raw_max)
    if min_dec is not None and min_dec < 0:
        min_dec = Decimal("0")
    if max_dec is not None and max_dec < 0:
        max_dec = Decimal("0")

    price_warning = None
    if min_dec is not None and max_dec is not None and min_dec > max_dec:
        min_dec, max_dec = max_dec, min_dec
        price_warning = "Minimum price was higher than maximum price — range adjusted automatically."

    min_price = str(int(min_dec) if min_dec == min_dec.to_integral_value() else min_dec) if min_dec is not None else ""
    max_price = str(int(max_dec) if max_dec == max_dec.to_integral_value() else max_dec) if max_dec is not None else ""

    page_number = request.GET.get("page", 1)
    try:
        page_number = int(page_number)
    except ValueError:
        page_number = 1

    query_params = request.GET.copy()
    if "page" in query_params:
        query_params.pop("page")

    ver = _get_catalog_cache_ver()
    list_cache_key = (
        f"fruitables_shop_page_v{ver}_{request.path}_{query_params.urlencode()}_p{page_number}"
        if len(query_params.urlencode()) < 160
        else None
    )
    pid_page = cache.get(list_cache_key) if list_cache_key else None

    if pid_page is None:
        if price_range == "under_100":
            pid = pid.filter(products_price__lt=100)
        elif price_range == "100_250":
            pid = pid.filter(products_price__gte=100, products_price__lte=250)
        elif price_range == "above_250":
            pid = pid.filter(products_price__gt=250)

        if min_dec is not None and max_dec is not None:
            pid = pid.filter(products_price__gte=min_dec, products_price__lte=max_dec)
        elif min_dec is not None:
            pid = pid.filter(products_price__gte=min_dec)
        elif max_dec is not None:
            pid = pid.filter(products_price__lte=max_dec)

        if season_filter == "winter":
            pid = pid.filter(Q(season_tag="winter") | Q(season__icontains="Winter"))
        elif season_filter == "summer":
            pid = pid.filter(Q(season_tag="summer") | Q(season__icontains="Summer"))
        elif season_filter == "monsoon":
            pid = pid.filter(Q(season_tag="monsoon") | Q(season__icontains="Monsoon"))
        elif season_filter == "all_year":
            pid = pid.filter(Q(season_tag="all_year") | Q(season__icontains="All Year"))

        if trending_filter == "1":
            pid = pid.filter(is_trending=True)
        if bestseller_filter == "1":
            pid = pid.filter(is_bestseller=True)

        if in_stock == "1":
            pid = pid.filter(stock_qty__gt=0)

        if sort_by == "price_asc":
            pid = pid.order_by("products_price", "id")
        elif sort_by == "price_desc":
            pid = pid.order_by("-products_price", "id")
        elif sort_by == "top_rated":
            pid = pid.annotate(avg_rating=Avg("reviews__rating")).order_by(F("avg_rating").desc(nulls_last=True), "-is_bestseller", "id")
        elif sort_by == "bestsellers":
            pid = pid.annotate(order_hits=Count("orderitem")).order_by("-is_bestseller", "-order_hits", "id")
        elif sort_by == "newest":
            pid = pid.order_by("-date", "-id")
        else:
            pid = pid.annotate(order_hits=Count("orderitem")).order_by("-is_trending", "-is_bestseller", "-order_hits", "id")

        pid = pid.prefetch_related("variants", "category", "reviews")

        paginator = Paginator(pid, 15)
        pid_page = paginator.get_page(page_number)
        # Materialize current page objects once so cache avoids re-querying DB
        pid_page.object_list = list(pid_page.object_list)
        if list_cache_key:
            cache.set(list_cache_key, pid_page, timeout=45)

    show_page = pid_page.paginator.get_elided_page_range(pid_page.number, on_each_side=1, on_ends=1)

    context = {
        "pid": pid_page,
        "cid": cid,
        "colour_id": colour_id,
        "size_id": size_id,
        "show_page": show_page,
        "wishlist_ids": wishlist_ids,
        "featured_products": featured_products,
        "query_params": query_params.urlencode(),
        "sort_by": sort_by,
        "price_range": price_range,
        "season_filter": season_filter,
        "trending_filter": trending_filter,
        "bestseller_filter": bestseller_filter,
        "in_stock": in_stock,
        "min_price": min_price,
        "max_price": max_price,
        "price_warning": price_warning,
    }
    if extra_context:
        context.update(extra_context)

    return render(request, "shop.html", context)


def shop(request):
    pid = new_products.objects.all()
    raw_category = request.GET.get("category")
    category_id = _parse_positive_int(raw_category)
    src = request.GET.get("q", "").strip()

    if category_id:
        pid = pid.filter(category_id=category_id)
    if src:
        pid = pid.filter(products_name__icontains=src)

    return _render_shop_listing(
        request,
        pid,
        {
            "src": src,
            "selected_category": str(category_id) if category_id else "",
            "is_filtered": bool(
                category_id
                or src
                or request.GET.get("price_range")
                or _parse_decimal(request.GET.get("min_price")) is not None
                or _parse_decimal(request.GET.get("max_price")) is not None
                or request.GET.get("season")
                or request.GET.get("trending")
                or request.GET.get("bestseller")
                or request.GET.get("in_stock")
            ),
        },
    )


def search(request):
    src = request.GET.get("q", "").strip()
    if src:
        pid = new_products.objects.filter(products_name__icontains=src)
    else:
        pid = new_products.objects.all()

    return _render_shop_listing(
        request,
        pid,
        {
            "src": src,
            "is_search": True,
            "is_filtered": bool(src),
        },
    )


def _user_has_verified_purchase(user_id, product):
    """Return True only when the user actually paid for, ordered COD, or received the product."""
    if not user_id:
        return False
    return (
        OrderItem.objects.filter(user_id=user_id, product=product)
        .filter(
            Q(order__payment_status="Paid")
            | Q(order__payment_status="COD")
            | Q(order__order_status="Delivered")
        )
        .exclude(order__payment_status="Cancelled")
        .exclude(order__order_status="Cancelled")
        .exists()
    )


def shop_detail(request):
    product_id = request.GET.get("new_products")
    if product_id:
        if not product_id.isdigit():
            raise Http404("Product not found")
        target_id = int(product_id)
        if request.session.get("last_viewed_product_id") != target_id:
            request.session["last_viewed_product_id"] = target_id
            request.session.modified = True
    else:
        last_id = request.session.get("last_viewed_product_id")
        target_id = last_id if last_id else None

    ver = _get_catalog_cache_ver()
    detail_cache_key = f"fruitables_detail_v{ver}_{target_id}" if target_id else None
    public_detail = cache.get(detail_cache_key) if detail_cache_key else None

    if public_detail is None:
        if target_id:
            product = get_object_or_404(
                new_products.objects.select_related("category").prefetch_related("variants", "reviews"),
                id=target_id,
            )
        else:
            product = (
                new_products.objects.select_related("category")
                .prefetch_related("variants", "reviews")
                .order_by("-date")
                .first()
            )
            if product is None:
                return redirect("shop")
            target_id = product.id
            detail_cache_key = f"fruitables_detail_v{ver}_{target_id}"

        cat_name = (product.category.name or "").lower()
        if "fruit" in cat_name:
            related_qs = new_products.objects.filter(category__name__icontains="Fruit")
        elif "vegetable" in cat_name:
            related_qs = new_products.objects.filter(category__name__icontains="Vegetable")
        else:
            related_qs = new_products.objects.filter(category=product.category)

        related = list(
            related_qs.exclude(id=product.id)
            .select_related("category")
            .prefetch_related("variants", "reviews")
            .annotate(
                same_cat=Case(
                    When(category=product.category, then=Value(0)),
                    default=Value(1),
                    output_field=IntegerField(),
                )
            )
            .order_by("same_cat", "-date")[:8]
        )
        reviews = list(product.reviews.select_related("user").order_by("-created_at"))
        variants = product.get_variants_list()
        public_detail = {
            "product": product,
            "variants": variants,
            "related": related,
            "reviews": reviews,
        }
        cache.set(detail_cache_key, public_detail, timeout=60)

    product = public_detail["product"]
    facets = _get_cached_shop_facets()
    user_id = request.session.get("user_id")
    can_review = False
    existing_review = None
    if user_id:
        can_review = _user_has_verified_purchase(user_id, product)
        existing_review = Review.objects.filter(user_id=user_id, product=product).first()

    return render(
        request,
        "shop_detail.html",
        {
            "cid": facets["cid"],
            "colour_id": facets["colour_id"],
            "size_id": facets["size_id"],
            "product": product,
            "variants": public_detail["variants"],
            "related": public_detail["related"],
            "reviews": public_detail["reviews"],
            "can_review": can_review,
            "existing_review": existing_review,
        },
    )


@require_POST
def submit_review(request, product_id):
    user_id = request.session.get("user_id")
    if not user_id:
        if _is_ajax(request):
            return JsonResponse({"status": "login_required"}, status=401)
        return redirect("login")

    product = get_object_or_404(new_products, id=product_id)

    has_purchased = _user_has_verified_purchase(user_id, product)
    if not has_purchased:
        msg = "Only verified buyers who purchased this product can write a review."
        if _is_ajax(request):
            return JsonResponse({"status": "error", "message": msg}, status=403)
        messages.error(request, msg)
        return redirect(f"{reverse('shop_detail')}?new_products={product.id}#nav-mission")

    raw_rating = (request.POST.get("rating") or "").strip()
    try:
        rating = int(raw_rating)
    except (ValueError, TypeError):
        rating = None
    if rating is None or not (1 <= rating <= 5):
        msg = "Please select a valid star rating between 1 and 5."
        if _is_ajax(request):
            return JsonResponse({"status": "error", "message": msg}, status=400)
        messages.error(request, msg)
        return redirect(f"{reverse('shop_detail')}?new_products={product.id}#nav-mission")

    comment = request.POST.get("comment", "").strip()
    if not comment:
        msg = "Please write a short review comment."
        if _is_ajax(request):
            return JsonResponse({"status": "error", "message": msg}, status=400)
        messages.error(request, msg)
        return redirect(f"{reverse('shop_detail')}?new_products={product.id}#nav-mission")

    rev, _ = Review.objects.update_or_create(
        user_id=user_id,
        product=product,
        defaults={"rating": rating, "comment": comment},
    )
    _bump_catalog_cache(product.id)
    if _is_ajax(request):
        return JsonResponse({
            "status": "saved",
            "message": "Thank you! Your verified review has been saved.",
            "review": {
                "user_name": rev.user.name or "Customer",
                "rating": rev.rating,
                "comment": rev.comment,
                "created_at": rev.created_at.strftime("%d %b %Y"),
            },
            "average_rating": product.average_rating,
            "review_count": product.review_count,
        })
    messages.success(request, "Thank you! Your verified review has been saved.")
    return redirect(f"{reverse('shop_detail')}?new_products={product.id}#nav-mission")


# ---------------------------------------------------------------------------
# Cart & Wishlist Views
# ---------------------------------------------------------------------------

@require_POST
def add_to_cart(request):
    try:
        data = json.loads(request.body)
        product_id = _parse_positive_int(data.get("product_id"))
        quantity = int(data.get("quantity", 1))
        variant_id = data.get("variant_id")
        variant_label = data.get("variant_label", "")
    except (ValueError, TypeError, AttributeError):
        return JsonResponse({"status": "error", "message": "Invalid request payload."}, status=400)
    if not product_id:
        return JsonResponse({"status": "error", "message": "Invalid product."}, status=400)
    quantity = max(1, min(quantity, 99))

    user_id = request.session.get("user_id")
    if not user_id:
        return JsonResponse({"status": "login_required"}, status=401)

    with transaction.atomic():
        app_user.objects.select_for_update().get(id=user_id)
        product = get_object_or_404(
            new_products.objects.select_for_update().prefetch_related("variants"),
            id=product_id,
        )
        if product.stock_qty <= 0:
            return JsonResponse({"status": "out_of_stock", "message": f"{product.products_name} is Sold Out!"})

        lbl, unit_price = _resolve_variant_and_price(
            product, variant_label=variant_label, variant_id=variant_id
        )
        cart = Cart.objects.filter(user_id=user_id).first()
        if cart is None:
            cart, _ = Cart.objects.get_or_create(user_id=user_id)

        prod_items = list(CartItem.objects.filter(cart=cart, product=product))
        existing_total_for_product = sum(ci.quantity for ci in prod_items)
        if existing_total_for_product + quantity > new_products.MAX_PER_ORDER:
            remaining_cap = max(0, new_products.MAX_PER_ORDER - existing_total_for_product)
            return JsonResponse({
                "status": "out_of_stock",
                "message": (
                    f"Maximum {new_products.MAX_PER_ORDER} units of {product.products_name} allowed per order"
                    f" ({remaining_cap} more can be added)."
                ),
            })
        if existing_total_for_product + quantity > product.stock_qty:
            return JsonResponse({
                "status": "out_of_stock",
                "message": f"{product.products_name} does not have enough stock available.",
            })

        cart_item = next((ci for ci in prod_items if ci.variant_label == lbl), None)
        if cart_item is None:
            cart_item = CartItem.objects.create(
                cart=cart,
                product=product,
                variant_label=lbl,
                quantity=quantity,
                unit_price=unit_price,
            )
        else:
            cart_item.quantity = min(new_products.MAX_PER_ORDER, cart_item.quantity + quantity)
            cart_item.unit_price = unit_price
            cart_item.save(update_fields=["quantity", "unit_price"])

    db_items = list(cart.items.select_related("product").all())
    _sync_session_from_db(request, user_id, cart, db_items=db_items)
    total_qty = sum(i.quantity for i in db_items)
    return JsonResponse({
        "status": "added",
        "cart_count": total_qty,
        "variant_label": lbl,
        "product_id": product.id,
        "item_id": cart_item.id,
        "item_qty": cart_item.quantity,
        "cart_map": _build_cart_map(cart, db_items=db_items),
    })


@require_POST
def buy_now(request, product_id):
    user_id = request.session.get("user_id")
    if not user_id:
        return redirect("login")

    product = get_object_or_404(new_products, id=product_id)
    variant_id = request.POST.get("variant_id")
    variant_label = request.POST.get("variant_label", "")
    lbl, unit_price = _resolve_variant_and_price(
        product, variant_label=variant_label, variant_id=variant_id
    )
    _, stock_err = _add_product_to_cart_db(
        request, user_id, product, quantity=1, variant_label=lbl, unit_price=unit_price
    )
    if stock_err:
        messages.error(request, stock_err)
        return redirect(f"{reverse('shop_detail')}?new_products={product.id}")
    return redirect("cart")


def _coupon_user_usage_exceeded(coupon, user_id):
    if not coupon or not coupon.max_uses_per_user:
        return False
    used_count = (
        Order.objects.filter(user_id=user_id, coupon_code__iexact=coupon.name)
        .exclude(order_status="Cancelled")
        .exclude(payment_status="Cancelled")
        .exclude(_pending_online_draft_q())
        .count()
    )
    return used_count >= coupon.max_uses_per_user


def _resolve_active_coupon_discount(request, user_id, subtotal):
    """Validate and return (coupon_code, discount_amount) for the active cart subtotal."""
    coupons = Coupon.objects.filter(Q(user__isnull=True) | Q(user_id=user_id), active=True)
    coupon_code = request.session.get("coupon")
    if coupon_code:
        applied_coupon = coupons.filter(name__iexact=coupon_code).first()
        if (
            applied_coupon
            and applied_coupon.is_valid_today()
            and subtotal >= applied_coupon.min_cart_value
            and not _coupon_user_usage_exceeded(applied_coupon, user_id)
        ):
            discount = applied_coupon.price_off
            request.session["coupon"] = applied_coupon.name
            request.session["discount"] = discount
            return applied_coupon.name, discount
        request.session.pop("coupon", None)
        request.session.pop("discount", None)
    return None, 0


def _build_cart_summary_json(request, user_id, extra=None, cart=None, db_items=None):
    cart_items, subtotal, total_qty = _get_user_cart_data(
        request, user_id, cart=cart, db_items=db_items, skip_session_sync=(db_items is not None)
    )
    free_threshold = 500
    shipping = 50 if 0 < subtotal < free_threshold else 0
    free_delivery_remaining = max(0, round(free_threshold - subtotal, 2)) if subtotal > 0 else free_threshold
    free_delivery_progress = min(100, int((subtotal / free_threshold) * 100)) if subtotal > 0 else 0

    coupon_code, discount = _resolve_active_coupon_discount(request, user_id, subtotal)

    grand_total = max(0, round(subtotal + shipping - discount, 2))
    payload = {
        "subtotal": subtotal,
        "shipping": shipping,
        "discount": discount,
        "coupon_code": coupon_code,
        "grand_total": grand_total,
        "cart_count": total_qty,
        "free_delivery_remaining": free_delivery_remaining,
        "free_delivery_progress": free_delivery_progress,
        "cod_allowed": subtotal <= 500,
        "empty": len(cart_items) == 0,
        "has_stock_issue": any(item.get("stock_issue") for item in cart_items),
        "item_states": {
            str(item["cart_item_id"]): {
                "price": item["price"],
                "total": item["total"],
                "stock_issue": item["stock_issue"],
            }
            for item in cart_items
        },
        "cart_map": {
            f"{item['id']}__{(item['variant_label'] or '').strip().lower()}": {
                "item_id": item["cart_item_id"],
                "product_id": int(item["id"]),
                "variant_label": (item["variant_label"] or "").strip(),
                "quantity": item["quantity"],
            }
            for item in cart_items
        },
    }
    if extra:
        payload.update(extra)
    return payload


@require_POST
def set_cart_qty(request):
    """Coalesced Swiggy/Instamart-style cart quantity setter (supports single item or batch items)."""
    user_id = request.session.get("user_id")
    if not user_id:
        return JsonResponse({"status": "login_required"}, status=401)

    try:
        payload = json.loads(request.body or "{}")
    except (ValueError, TypeError, AttributeError):
        return JsonResponse({"status": "error", "message": "Invalid JSON payload."}, status=400)

    raw_items = payload.get("items")
    if isinstance(raw_items, list):
        if len(raw_items) > 50:
            return JsonResponse({"status": "error", "message": "Too many items in one sync batch."}, status=400)
        entries = raw_items
    else:
        entries = [payload]

    include_summary = bool(payload.get("include_summary"))

    parsed_ops = []
    for raw in entries:
        if not isinstance(raw, dict):
            continue
        pid = _parse_positive_int(raw.get("product_id"))
        item_id = _parse_positive_int(raw.get("item_id"))
        if not pid and not item_id:
            continue
        try:
            qty = int(raw.get("quantity", 0))
        except (ValueError, TypeError):
            continue
        qty = max(0, min(qty, 999))
        parsed_ops.append({
            "product_id": pid,
            "item_id": item_id,
            "variant_id": raw.get("variant_id"),
            "variant_label": (raw.get("variant_label") or "").strip(),
            "quantity": qty,
            "client_key": str(raw.get("key") or ""),
        })

    if not parsed_ops:
        return JsonResponse({"status": "error", "message": "No valid cart items provided."}, status=400)

    warnings = []
    op_results = []
    with transaction.atomic():
        app_user.objects.select_for_update().get(id=user_id)
        cart = Cart.objects.filter(user_id=user_id).first()
        if cart is None:
            cart, _ = Cart.objects.get_or_create(user_id=user_id)

        db_items = list(cart.items.select_related("product").prefetch_related("product__variants").all())
        by_id = {ci.id: ci for ci in db_items}

        # Collect all referenced product IDs and lock products in ascending ID order (deadlock-free)
        pid_set = set()
        for op in parsed_ops:
            if op["product_id"]:
                pid_set.add(op["product_id"])
            elif op["item_id"] and op["item_id"] in by_id:
                pid_set.add(by_id[op["item_id"]].product_id)

        locked_products = {
            p.id: p
            for p in new_products.objects.select_for_update()
            .prefetch_related("variants")
            .filter(id__in=sorted(pid_set))
            .order_by("id")
        } if pid_set else {}

        for op in parsed_ops:
            cart_item = None
            if op["item_id"] and op["item_id"] in by_id:
                cart_item = by_id[op["item_id"]]
            elif op["product_id"]:
                vl_low = op["variant_label"].lower()
                if vl_low:
                    cart_item = next(
                        (
                            ci for ci in db_items
                            if ci.product_id == op["product_id"]
                            and (ci.variant_label or "").strip().lower() == vl_low
                        ),
                        None,
                    )
                else:
                    cart_item = next((ci for ci in db_items if ci.product_id == op["product_id"]), None)

            prod = locked_products.get(cart_item.product_id if cart_item else op["product_id"])
            desired_qty = op["quantity"]
            warn_msg = ""

            if not prod:
                if desired_qty > 0:
                    warn_msg = "Product is no longer available."
                    warnings.append(warn_msg)
                op_results.append({
                    "key": op["client_key"],
                    "product_id": op["product_id"],
                    "variant_label": op["variant_label"],
                    "item_id": None,
                    "item_qty": 0,
                    "item_price": 0.0,
                    "item_total": 0.0,
                    "item_removed": True,
                    "warning": warn_msg,
                })
                continue

            if desired_qty <= 0:
                resolved_lbl = cart_item.variant_label if cart_item else op["variant_label"]
                old_id = cart_item.id if cart_item else op["item_id"]
                if cart_item:
                    cart_item.delete()
                    db_items = [ci for ci in db_items if ci.id != cart_item.id]
                    by_id.pop(cart_item.id, None)
                op_results.append({
                    "key": op["client_key"],
                    "product_id": prod.id,
                    "variant_label": resolved_lbl,
                    "item_id": old_id,
                    "item_qty": 0,
                    "item_price": 0.0,
                    "item_total": 0.0,
                    "item_removed": True,
                    "warning": "",
                })
                continue

            resolved_lbl, live_price = _resolve_variant_and_price(
                prod,
                variant_label=(cart_item.variant_label if cart_item else op["variant_label"]),
                variant_id=op["variant_id"],
            )
            if cart_item is None:
                vl_low = (resolved_lbl or "").strip().lower()
                cart_item = next(
                    (
                        ci for ci in db_items
                        if ci.product_id == prod.id and (ci.variant_label or "").strip().lower() == vl_low
                    ),
                    None,
                )

            other_variant_qty = sum(
                ci.quantity for ci in db_items
                if ci.product_id == prod.id and (cart_item is None or ci.id != cart_item.id)
            )
            max_by_order = max(0, new_products.MAX_PER_ORDER - other_variant_qty)
            max_by_stock = max(0, prod.stock_qty - other_variant_qty)
            allowed_qty = min(max_by_order, max_by_stock)

            final_qty = desired_qty
            if prod.stock_qty <= 0:
                final_qty = 0
                warn_msg = f"{prod.products_name} is Sold Out!"
            elif desired_qty > allowed_qty:
                final_qty = allowed_qty
                if max_by_stock < max_by_order:
                    warn_msg = f"Only {allowed_qty} unit(s) of {prod.products_name} available in stock."
                else:
                    warn_msg = f"Maximum {new_products.MAX_PER_ORDER} units of {prod.products_name} allowed per order."

            if warn_msg:
                warnings.append(warn_msg)

            if final_qty <= 0:
                old_id = cart_item.id if cart_item else None
                if cart_item:
                    cart_item.delete()
                    db_items = [ci for ci in db_items if ci.id != cart_item.id]
                    by_id.pop(cart_item.id, None)
                op_results.append({
                    "key": op["client_key"],
                    "product_id": prod.id,
                    "variant_label": resolved_lbl,
                    "item_id": old_id,
                    "item_qty": 0,
                    "item_price": float(live_price),
                    "item_total": 0.0,
                    "item_removed": True,
                    "warning": warn_msg,
                })
            elif cart_item is None:
                cart_item = CartItem.objects.create(
                    cart=cart,
                    product=prod,
                    variant_label=resolved_lbl,
                    quantity=final_qty,
                    unit_price=live_price,
                )
                cart_item.product = prod
                db_items.append(cart_item)
                by_id[cart_item.id] = cart_item
                unit_p = float(cart_item.effective_price)
                op_results.append({
                    "key": op["client_key"],
                    "product_id": prod.id,
                    "variant_label": resolved_lbl,
                    "item_id": cart_item.id,
                    "item_qty": final_qty,
                    "item_price": unit_p,
                    "item_total": round(unit_p * final_qty, 2),
                    "item_removed": False,
                    "warning": warn_msg,
                })
            else:
                changed_fields = []
                if cart_item.quantity != final_qty:
                    cart_item.quantity = final_qty
                    changed_fields.append("quantity")
                if cart_item.unit_price != live_price:
                    cart_item.unit_price = live_price
                    changed_fields.append("unit_price")
                if cart_item.variant_label != resolved_lbl and resolved_lbl:
                    cart_item.variant_label = resolved_lbl
                    changed_fields.append("variant_label")
                if changed_fields:
                    cart_item.save(update_fields=changed_fields)
                unit_p = float(cart_item.effective_price)
                op_results.append({
                    "key": op["client_key"],
                    "product_id": prod.id,
                    "variant_label": cart_item.variant_label or resolved_lbl,
                    "item_id": cart_item.id,
                    "item_qty": final_qty,
                    "item_price": unit_p,
                    "item_total": round(unit_p * final_qty, 2),
                    "item_removed": False,
                    "warning": warn_msg,
                })

    _sync_session_from_db(request, user_id, cart, db_items=db_items)
    primary = op_results[-1] if op_results else {}
    top_warn = warnings[-1] if warnings else ""
    extra = {
        "status": "warning" if top_warn else "updated",
        "message": top_warn,
        "warnings": warnings,
        "results": op_results,
        "product_id": primary.get("product_id"),
        "variant_label": primary.get("variant_label", ""),
        "item_id": primary.get("item_id"),
        "item_qty": primary.get("item_qty", 0),
        "item_price": primary.get("item_price", 0.0),
        "item_total": primary.get("item_total", 0.0),
        "item_removed": primary.get("item_removed", False),
    }

    if include_summary:
        return JsonResponse(_build_cart_summary_json(request, user_id, extra, cart=cart, db_items=db_items))

    extra["cart_count"] = sum(ci.quantity for ci in db_items)
    extra["cart_map"] = _build_cart_map(cart, db_items=db_items)
    return JsonResponse(extra)


@require_POST
def update_cart(request, product_id, action):
    user_id = request.session.get("user_id")
    if not user_id:
        if _is_ajax(request):
            return JsonResponse({"status": "login_required"}, status=401)
        return redirect("login")

    item_id = request.POST.get("item_id") or request.GET.get("item_id")
    variant_label = (request.POST.get("variant") or request.GET.get("variant") or "").strip()

    warning_msg = None
    item_removed = False
    item_qty = 0
    item_price = 0.0
    item_total = 0.0
    target_item_id = None
    resolved_variant_lbl = variant_label

    with transaction.atomic():
        app_user.objects.select_for_update().get(id=user_id)
        cart = _get_or_create_user_cart(user_id)
        db_items = list(cart.items.select_related("product").prefetch_related("product__variants").all())
        if item_id and str(item_id).isdigit():
            target_id = int(item_id)
            cart_item = next((ci for ci in db_items if ci.id == target_id), None)
        elif variant_label:
            vl_low = variant_label.lower()
            cart_item = next(
                (ci for ci in db_items if ci.product_id == product_id and (ci.variant_label or "").strip().lower() == vl_low),
                None,
            )
        else:
            cart_item = next((ci for ci in db_items if ci.product_id == product_id), None)

        target_item_id = cart_item.id if cart_item else None
        resolved_variant_lbl = cart_item.variant_label if cart_item else variant_label

        if cart_item:
            locked_prod = new_products.objects.select_for_update().prefetch_related("variants").get(id=cart_item.product_id)
            cart_item.product = locked_prod
            if action == "increase":
                existing_total = sum(ci.quantity for ci in db_items if ci.product_id == cart_item.product_id)
                if existing_total + 1 > new_products.MAX_PER_ORDER:
                    warning_msg = f"Maximum {new_products.MAX_PER_ORDER} units of {locked_prod.products_name} allowed per order."
                    if not _is_ajax(request):
                        messages.warning(request, warning_msg)
                elif existing_total + 1 > locked_prod.stock_qty:
                    warning_msg = f"Requested quantity for {locked_prod.products_name} is unavailable in stock."
                    if not _is_ajax(request):
                        messages.warning(request, warning_msg)
                else:
                    cart_item.quantity = min(new_products.MAX_PER_ORDER, cart_item.quantity + 1)
                    cart_item.save(update_fields=["quantity"])
            elif action == "decrease":
                cart_item.quantity -= 1
                if cart_item.quantity <= 0:
                    cart_item.delete()
                    db_items = [ci for ci in db_items if ci.id != cart_item.id]
                    item_removed = True
                else:
                    cart_item.save(update_fields=["quantity"])

            if not item_removed:
                _, live_price = _resolve_variant_and_price(
                    locked_prod, variant_label=cart_item.variant_label
                )
                if cart_item.unit_price != live_price:
                    cart_item.unit_price = live_price
                    cart_item.save(update_fields=["unit_price"])
                item_qty = cart_item.quantity
                item_price = float(cart_item.effective_price)
                item_total = round(item_price * cart_item.quantity, 2)
        else:
            item_removed = True

    _sync_session_from_db(request, user_id, cart, db_items=db_items)

    if _is_ajax(request):
        return JsonResponse(_build_cart_summary_json(request, user_id, {
            "status": "warning" if warning_msg else "updated",
            "message": warning_msg or "",
            "product_id": product_id,
            "variant_label": resolved_variant_lbl,
            "item_id": target_item_id,
            "item_qty": item_qty,
            "item_price": item_price,
            "item_total": item_total,
            "item_removed": item_removed,
        }, cart=cart, db_items=db_items))

    if (
        request.resolver_match
        and request.resolver_match.url_name == "chackout_update_cart"
    ) or request.GET.get("next") == "chackout" or request.POST.get("next") == "chackout":
        return redirect("chackout")
    return redirect("cart")


@require_POST
def remove_from_cart(request, product_id):
    user_id = request.session.get("user_id")
    if not user_id:
        if _is_ajax(request):
            return JsonResponse({"status": "login_required"}, status=401)
        return redirect("login")

    cart = _get_or_create_user_cart(user_id)
    item_id = request.POST.get("item_id") or request.GET.get("item_id")
    variant_label = (request.POST.get("variant") or request.GET.get("variant") or "").strip()

    removed_item_id = None
    if item_id and str(item_id).isdigit():
        removed_item_id = int(item_id)
        CartItem.objects.filter(id=removed_item_id, cart=cart).delete()
    elif variant_label:
        target = CartItem.objects.filter(
            cart=cart, product_id=product_id, variant_label=variant_label
        ).first()
        if target:
            removed_item_id = target.id
            target.delete()
    else:
        qs = CartItem.objects.filter(cart=cart, product_id=product_id)
        if qs.count() == 1:
            target = qs.first()
            removed_item_id = target.id
            target.delete()
        elif qs.exists():
            msg = "Please remove the specific pack variant you want to delete."
            if _is_ajax(request):
                return JsonResponse({"status": "error", "message": msg}, status=400)
            messages.warning(request, msg)
    _sync_session_from_db(request, user_id, cart)

    if _is_ajax(request):
        return JsonResponse(_build_cart_summary_json(request, user_id, {
            "status": "removed",
            "item_id": removed_item_id,
        }))

    if request.GET.get("next") == "chackout" or request.POST.get("next") == "chackout":
        return redirect("chackout")
    return redirect("cart")


def cart_view(request):
    user_id = request.session.get("user_id")
    if not user_id:
        return redirect("login")

    cart_items, subtotal, _ = _get_user_cart_data(request, user_id)
    free_threshold = 500
    shipping = 50 if 0 < subtotal < free_threshold else 0
    free_delivery_remaining = max(0, round(free_threshold - subtotal, 2)) if subtotal > 0 else free_threshold
    free_delivery_progress = min(100, int((subtotal / free_threshold) * 100)) if subtotal > 0 else 0

    coupons_qs = (
        Coupon.objects.filter(Q(user__isnull=True) | Q(user_id=user_id), active=True)
        .filter(Q(expiry_date__isnull=True) | Q(expiry_date__gte=timezone.localdate()))
        .order_by("min_cart_value", "id")
    )
    used_counts_by_code = {
        (row["coupon_code"] or "").strip().lower(): row["cnt"]
        for row in (
            Order.objects.filter(user_id=user_id)
            .exclude(coupon_code="")
            .exclude(order_status="Cancelled")
            .exclude(payment_status="Cancelled")
            .exclude(_pending_online_draft_q())
            .values("coupon_code")
            .annotate(cnt=Count("id"))
        )
    }
    coupons = []
    for c in coupons_qs:
        used_cnt = used_counts_by_code.get((c.name or "").strip().lower(), 0)
        c.is_used_by_user = bool(c.max_uses_per_user and used_cnt >= c.max_uses_per_user)
        coupons.append(c)

    if request.method == "POST":
        code = request.POST.get("coupon", "").strip()
        coupon = coupons_qs.filter(name__iexact=code).first()

        ok = False
        if not coupon:
            msg = "Invalid, expired, or inactive coupon code."
            if not _is_ajax(request):
                messages.error(request, msg)
        elif _coupon_user_usage_exceeded(coupon, user_id):
            msg = f"You have already used coupon {coupon.name} the maximum allowed times."
            if not _is_ajax(request):
                messages.error(request, msg)
        elif subtotal < coupon.min_cart_value:
            msg = f"Minimum cart value ₹{coupon.min_cart_value} required for {coupon.name}."
            if not _is_ajax(request):
                messages.error(request, msg)
        else:
            request.session["coupon"] = coupon.name
            request.session["discount"] = coupon.price_off
            ok = True
            msg = f"Coupon {coupon.name} applied! ₹{coupon.price_off} off."
            if not _is_ajax(request):
                messages.success(request, msg)

        if _is_ajax(request):
            return JsonResponse(_build_cart_summary_json(request, user_id, {
                "ok": ok,
                "message": msg,
            }))
        return redirect("cart")

    coupon_code, discount = _resolve_active_coupon_discount(request, user_id, subtotal)

    grand_total = max(0, round(subtotal + shipping - discount, 2))

    cart_product_ids = [int(i["id"]) for i in cart_items]
    frequently_bought = (
        new_products.objects.filter(stock_qty__gt=0)
        .exclude(id__in=cart_product_ids)
        .select_related("category")
        .prefetch_related("variants", "reviews")
        .order_by("-is_bestseller", "-is_trending", "-date", "id")[:12]
    )

    return render(
        request,
        "cart.html",
        {
            "cart_items": cart_items,
            "subtotal": subtotal,
            "shipping": shipping,
            "discount": discount,
            "grand_total": grand_total,
            "coupon_code": coupon_code,
            "coupons": coupons,
            "free_delivery_remaining": free_delivery_remaining,
            "free_delivery_progress": free_delivery_progress,
            "frequently_bought": frequently_bought,
            "has_stock_issue": any(item.get("stock_issue") for item in cart_items),
        },
    )


@require_POST
def remove_coupon(request):
    request.session.pop("coupon", None)
    request.session.pop("discount", None)
    user_id = request.session.get("user_id")
    if _is_ajax(request) and user_id:
        return JsonResponse(_build_cart_summary_json(request, user_id, {
            "ok": True,
            "message": "Coupon removed.",
        }))
    messages.info(request, "Coupon removed.")
    return redirect("cart")


@require_POST
def add_to_wishlist(request):
    try:
        data = json.loads(request.body)
        product_id = _parse_positive_int(data.get("product_id"))
    except Exception:
        return JsonResponse({"status": "error", "msg": "Invalid JSON"}, status=400)

    user_id = request.session.get("user_id")
    if not user_id:
        return JsonResponse({"status": "login_required"}, status=401)
    if not product_id:
        return JsonResponse({"status": "error", "msg": "Invalid product"}, status=400)

    deleted_count, _ = Wishlist.objects.filter(user_id=user_id, product_id=product_id).delete()
    if deleted_count > 0:
        status = "removed"
    else:
        if not new_products.objects.filter(id=product_id).exists():
            return JsonResponse({"status": "error", "msg": "Product not found"}, status=404)
        Wishlist.objects.get_or_create(user_id=user_id, product_id=product_id)
        status = "added"

    wishlist_count = Wishlist.objects.filter(user_id=user_id).count()
    return JsonResponse({"status": status, "wishlist_count": wishlist_count})


def wishlist(request):
    user_id = request.session.get("user_id")
    if not user_id:
        return redirect("login")

    wishlist_items = (
        Wishlist.objects.filter(user_id=user_id)
        .select_related("product")
        .prefetch_related("product__variants")
    )
    return render(request, "wishlist.html", {"wishlist_items": wishlist_items})


@require_POST
def remove_wishlist(request, id):
    user_id = request.session.get("user_id")
    if not user_id:
        if _is_ajax(request):
            return JsonResponse({"status": "login_required"}, status=401)
        return redirect("login")

    item = get_object_or_404(Wishlist, id=id, user_id=user_id)
    item.delete()
    if _is_ajax(request):
        return JsonResponse({
            "status": "removed",
            "wishlist_count": Wishlist.objects.filter(user_id=user_id).count(),
        })
    return redirect("wishlist")


# ---------------------------------------------------------------------------
# Checkout, Orders, Tracking & Static Info Views
# ---------------------------------------------------------------------------

def contact(request):
    error = None
    success = None
    form_data = {"name": "", "email": "", "message": ""}
    if request.method == "POST":
        name = request.POST.get("name", "").strip()
        email = request.POST.get("email", "").strip()
        message = request.POST.get("message", "").strip()
        form_data = {"name": name, "email": email, "message": message}
        if not name or not email or not message:
            error = "Please fill out your name, email, and message."
        elif not _is_valid_email(email):
            error = "Please enter a valid email address."
        else:
            ContactMessage.objects.create(name=name, email=email, message=message)
            if settings.DEFAULT_FROM_EMAIL:
                try:
                    send_mail(
                        f"Fruitables Contact Inquiry from {name}",
                        f"From: {name} <{email}>\n\n{message}",
                        settings.DEFAULT_FROM_EMAIL,
                        [settings.DEFAULT_FROM_EMAIL],
                        fail_silently=True,
                    )
                except Exception:
                    pass
            success = "Thank you! Your message has been received. Our Ahmedabad team will respond shortly."
            form_data = {"name": "", "email": "", "message": ""}
    faqs = BotFAQ.objects.filter(is_active=True).order_by("sort_order", "id")
    return render(
        request,
        "contact.html",
        {"error": error, "success": success, "form_data": form_data, "faqs": faqs},
    )


@require_POST
def subscribe_newsletter(request):
    email = (request.POST.get("newsletter_email") or "").strip().lower()
    if not email and request.content_type == "application/json":
        try:
            payload = json.loads(request.body)
            email = (payload.get("newsletter_email") or "").strip().lower()
        except Exception:
            email = ""
    if not email or not _is_valid_email(email):
        return JsonResponse({"status": "error", "message": "Please enter a valid email address."}, status=400)
    _, created = NewsletterSubscriber.objects.get_or_create(email=email)
    msg = (
        "Subscribed! Thank you for joining Fruitables."
        if created
        else "You're already subscribed to Fruitables updates!"
    )
    return JsonResponse({"status": "subscribed", "message": msg})


def chackout(request):
    user_id = request.session.get("user_id")
    if not user_id:
        return redirect("login")

    user = get_object_or_404(app_user, id=user_id)
    cart_items, subtotal, _ = _get_user_cart_data(request, user_id)

    shipping = 50 if 0 < subtotal < 500 else 0
    coupon_code, discount = _resolve_active_coupon_discount(request, user_id, subtotal)
    grand_total = max(0, round(subtotal + shipping - discount, 2))

    cod_allowed = subtotal <= 500
    wallet_balance = float(user.wallet_balance or 0)

    name_parts = (user.name or "").strip().split(" ", 1)
    first_name_prefill = name_parts[0] if name_parts else ""
    last_name_prefill = name_parts[1] if len(name_parts) > 1 else ""

    saved_addresses = list(
        SavedAddress.objects.filter(user_id=user_id).order_by("-updated_at", "-id")[: SavedAddress.MAX_PER_USER]
    )

    return render(
        request,
        "chackout.html",
        {
            "cart_items": cart_items,
            "subtotal": subtotal,
            "shipping": shipping,
            "grand_total": grand_total,
            "coupon_code": coupon_code,
            "discount": discount,
            "cod_allowed": cod_allowed,
            "has_stock_issue": any(item.get("stock_issue") for item in cart_items),
            "wallet_balance": wallet_balance,
            "razorpay_key_id": settings.RAZORPAY_KEY_ID,
            "user": user,
            "first_name_prefill": first_name_prefill,
            "last_name_prefill": last_name_prefill,
            "saved_addresses": saved_addresses,
            "saved_addresses_json": [a.to_dict() for a in saved_addresses],
            "max_saved_addresses": SavedAddress.MAX_PER_USER,
        },
    )


@require_POST
def save_address(request):
    user_id = request.session.get("user_id")
    if not user_id:
        return JsonResponse({"status": "login_required", "error": "Please log in."}, status=401)

    try:
        payload = json.loads(request.body) if (request.content_type or "").startswith("application/json") else request.POST
    except (ValueError, TypeError):
        return JsonResponse({"status": "error", "error": "Invalid request body."}, status=400)

    raw_label = (payload.get("label") or "Home").strip().title()
    if raw_label not in ("Home", "Office", "Other"):
        raw_label = "Other"

    address = (payload.get("address") or "").strip()
    city = (payload.get("city") or "").strip()
    zipcode = (payload.get("zipcode") or "").strip()
    country = (payload.get("country") or "India").strip() or "India"
    company = (payload.get("company") or "").strip()
    first_name = (payload.get("first_name") or "").strip()
    last_name = (payload.get("last_name") or "").strip()
    mobile = (payload.get("mobile") or "").strip()
    email = (payload.get("email") or "").strip()
    raw_addr_id = payload.get("address_id")
    addr_id = _parse_positive_int(raw_addr_id) if raw_addr_id else None

    if not address or not city or not zipcode:
        return JsonResponse(
            {"status": "error", "error": "Please enter Street Address, Town/City, and Postcode/Zip first."},
            status=400,
        )
    if mobile and not _is_valid_phone(mobile):
        return JsonResponse({"status": "error", "error": "Please enter a valid 10-digit mobile number."}, status=400)
    if email and not _is_valid_email(email):
        return JsonResponse({"status": "error", "error": "Please enter a valid email address."}, status=400)

    with transaction.atomic():
        app_user.objects.select_for_update().get(id=user_id)
        if addr_id:
            addr_obj = SavedAddress.objects.filter(id=addr_id, user_id=user_id).first()
            if not addr_obj:
                return JsonResponse({"status": "error", "error": "Saved address not found."}, status=404)
            addr_obj.label = raw_label
            addr_obj.first_name = first_name
            addr_obj.last_name = last_name
            addr_obj.company = company
            addr_obj.address = address
            addr_obj.city = city
            addr_obj.zipcode = zipcode
            addr_obj.country = country
            addr_obj.mobile = mobile
            addr_obj.email = email
            addr_obj.save()
        else:
            existing_count = SavedAddress.objects.filter(user_id=user_id).count()
            if existing_count >= SavedAddress.MAX_PER_USER:
                return JsonResponse(
                    {
                        "status": "limit_reached",
                        "error": f"You can save up to {SavedAddress.MAX_PER_USER} addresses. Delete or edit an existing address first.",
                        "max_addresses": SavedAddress.MAX_PER_USER,
                    },
                    status=400,
                )
            addr_obj = SavedAddress.objects.create(
                user_id=user_id,
                label=raw_label,
                first_name=first_name,
                last_name=last_name,
                company=company,
                address=address,
                city=city,
                zipcode=zipcode,
                country=country,
                mobile=mobile,
                email=email,
            )

    all_addrs = list(
        SavedAddress.objects.filter(user_id=user_id).order_by("-updated_at", "-id")[: SavedAddress.MAX_PER_USER]
    )
    return JsonResponse({
        "status": "saved",
        "address": addr_obj.to_dict(),
        "addresses": [a.to_dict() for a in all_addrs],
        "count": len(all_addrs),
        "max_addresses": SavedAddress.MAX_PER_USER,
    })


@require_POST
def delete_address(request, address_id):
    user_id = request.session.get("user_id")
    if not user_id:
        return JsonResponse({"status": "login_required", "error": "Please log in."}, status=401)

    deleted_count, _ = SavedAddress.objects.filter(id=address_id, user_id=user_id).delete()
    if not deleted_count:
        return JsonResponse({"status": "error", "error": "Address not found."}, status=404)

    all_addrs = list(
        SavedAddress.objects.filter(user_id=user_id).order_by("-updated_at", "-id")[: SavedAddress.MAX_PER_USER]
    )
    return JsonResponse({
        "status": "deleted",
        "addresses": [a.to_dict() for a in all_addrs],
        "count": len(all_addrs),
        "max_addresses": SavedAddress.MAX_PER_USER,
    })


@require_POST
def place_order(request):
    user_id = request.session.get("user_id")
    if not user_id:
        return JsonResponse({"error": "login_required"}, status=401)

    get_object_or_404(app_user, id=user_id)

    # Server-side validation of billing & shipping fields
    first_name = request.POST.get("first_name", "").strip()
    last_name = request.POST.get("last_name", "").strip()
    company = request.POST.get("company", "").strip()
    address = request.POST.get("address", "").strip()
    city = request.POST.get("city", "").strip()
    country = request.POST.get("country", "").strip()
    zipcode = request.POST.get("zipcode", "").strip()
    mobile = request.POST.get("mobile", "").strip()
    email = request.POST.get("email", "").strip()
    order_note = request.POST.get("order_note", "").strip()

    if not all([first_name, last_name, address, city, country, zipcode, mobile, email]):
        return JsonResponse({"error": "Please fill in all required billing and delivery fields."}, status=400)
    if not _is_valid_phone(mobile):
        return JsonResponse({"error": "Please enter a valid 10-digit mobile number."}, status=400)
    if not _is_valid_email(email):
        return JsonResponse({"error": "Please enter a valid email address."}, status=400)

    payment_method = (request.POST.get("payment_method", "Online") or "Online").strip()
    allowed_methods = ("Online", "Online (UPI)", "Card", "Net Banking", "Pay Later", "COD")
    if payment_method not in allowed_methods:
        return JsonResponse({"error": "Please select a valid payment method."}, status=400)

    try:
        delivery_tip = int(request.POST.get("delivery_tip", 0) or 0)
    except (ValueError, TypeError):
        delivery_tip = 0
    delivery_tip = max(0, min(delivery_tip, 500))

    delivery_type = request.POST.get("delivery_type", "Instant")
    if delivery_type not in ("Instant", "Scheduled"):
        delivery_type = "Instant"

    delivery_slot = request.POST.get("delivery_slot", "Instant (15-20 mins)").strip()
    if delivery_type == "Instant":
        delivery_slot = "Instant (Packing 3-4 mins, Delivery 5 mins)"
        eta = timezone.now() + timedelta(minutes=9)
    else:
        if not delivery_slot or "Instant" in delivery_slot:
            delivery_slot = "Evening (5 PM - 8 PM)"
        eta = timezone.now() + timedelta(hours=3)

    delivery_instructions = request.POST.get("delivery_instructions", "").strip()
    use_wallet = request.POST.get("use_wallet") in ("1", "true", "on", "yes")
    raw_idem = (
        request.POST.get("idempotency_key")
        or request.headers.get("X-Idempotency-Key")
        or ""
    ).strip()
    idempotency_key = raw_idem[:64] if raw_idem else None
    stale_pending_id = request.session.get("pending_order_id")

    class _CheckoutError(Exception):
        def __init__(self, message, status=400):
            super().__init__(message)
            self.message = message
            self.status = status

    def _run_checkout_tx():
        if idempotency_key:
            existing = Order.objects.select_related("user").filter(idempotency_key=idempotency_key).first()
            if existing:
                if existing.user_id != user_id:
                    raise _CheckoutError("Invalid order idempotency key.", status=409)
                rem_payable = max(
                    0.0,
                    round(float(existing.total_amount or 0) - float(existing.wallet_used or 0), 2),
                )
                return {
                    "created": False,
                    "order": existing,
                    "user": existing.user,
                    "payable_amount": rem_payable,
                    "effective_method": existing.payment_method,
                    "applied_coupon_code": existing.coupon_code,
                    "cleared_stale_id": None,
                }

        cleared_stale_id = None
        if stale_pending_id:
            with transaction.atomic():
                stale_user = app_user.objects.select_for_update().get(id=user_id)
                stale_order = (
                    Order.objects.select_for_update()
                    .filter(id=stale_pending_id, user_id=user_id, payment_status="Pending")
                    .first()
                )
                if stale_order:
                    _restore_order_stock_and_wallet(stale_order, user_id, locked_user=stale_user)
                    cleared_stale_id = stale_order.id
                    stale_order.delete()
                else:
                    cleared_stale_id = stale_pending_id

        with transaction.atomic():
            # Canonical lock hierarchy: app_user -> Order -> new_products(id asc) prevents deadlocks.
            user = app_user.objects.select_for_update().get(id=user_id)

            if idempotency_key:
                existing = Order.objects.filter(idempotency_key=idempotency_key, user_id=user_id).first()
                if existing:
                    rem_payable = max(
                        0.0,
                        round(float(existing.total_amount or 0) - float(existing.wallet_used or 0), 2),
                    )
                    return {
                        "created": False,
                        "order": existing,
                        "user": user,
                        "payable_amount": rem_payable,
                        "effective_method": existing.payment_method,
                        "applied_coupon_code": existing.coupon_code,
                        "cleared_stale_id": cleared_stale_id,
                    }

            cart = _get_or_create_user_cart(user_id)
            db_items = list(
                cart.items.select_related("product")
                .prefetch_related("product__variants")
                .order_by("product_id", "id")
            )
            if not db_items and request.session.get(f"cart_{user_id}"):
                _get_user_cart_data(request, user_id)
                db_items = list(
                    cart.items.select_related("product")
                    .prefetch_related("product__variants")
                    .order_by("product_id", "id")
                )
            if not db_items:
                raise _CheckoutError("Your cart is empty.", status=400)

            sorted_pids = sorted({ci.product_id for ci in db_items})
            locked_prods = {
                p.id: p
                for p in new_products.objects.select_for_update()
                .prefetch_related("variants")
                .filter(id__in=sorted_pids)
                .order_by("id")
            }

            qty_by_product = {}
            cart_items = []
            subtotal = 0.0
            for ci in db_items:
                prod = locked_prods.get(ci.product_id)
                if not prod:
                    raise _CheckoutError("One of the items in your cart is no longer available.", status=400)
                resolved_lbl, live_price = _resolve_variant_and_price(prod, variant_label=ci.variant_label)
                if ci.unit_price != live_price or (not ci.variant_label and resolved_lbl):
                    ci.unit_price = live_price
                    if not ci.variant_label and resolved_lbl:
                        ci.variant_label = resolved_lbl
                    ci.save(update_fields=["unit_price", "variant_label"])

                qty_by_product[prod.id] = qty_by_product.get(prod.id, 0) + ci.quantity
                unit_price_f = float(live_price)
                line_total_f = round(unit_price_f * ci.quantity, 2)
                subtotal += line_total_f
                cart_items.append({
                    "product": prod,
                    "name": prod.products_name,
                    "variant_label": ci.variant_label or prod.display_pack_weight,
                    "price": unit_price_f,
                    "quantity": ci.quantity,
                    "total": line_total_f,
                })
            subtotal = round(subtotal, 2)

            if payment_method == "COD" and subtotal > 500:
                raise _CheckoutError(
                    "Cash on Delivery is only available for orders up to ₹500. Please choose Online Payment.",
                    status=400,
                )

            for pid in sorted_pids:
                req_qty = qty_by_product[pid]
                prod = locked_prods.get(pid)
                if not prod:
                    raise _CheckoutError("One of the items in your cart is no longer available.", status=400)
                if req_qty > new_products.MAX_PER_ORDER:
                    raise _CheckoutError(
                        f"Maximum {new_products.MAX_PER_ORDER} units of {prod.products_name} allowed per order.",
                        status=400,
                    )
                if prod.stock_qty <= 0:
                    raise _CheckoutError(f"Sorry, {prod.products_name} is currently Sold Out.", status=400)
                if prod.stock_qty < req_qty:
                    raise _CheckoutError(
                        f"Sorry, requested quantity for {prod.products_name} is not available.",
                        status=400,
                    )

            shipping = 50 if 0 < subtotal < 500 else 0
            applied_coupon_code, discount = _resolve_active_coupon_discount(request, user_id, subtotal)
            items_after_discount = max(0.0, round(subtotal + shipping - discount, 2))
            grand_total = round(items_after_discount + delivery_tip, 2)

            wallet_used = 0.0
            payable_amount = grand_total
            if use_wallet and float(user.wallet_balance or 0) > 0:
                wallet_used = round(min(float(user.wallet_balance), grand_total), 2)
                payable_amount = round(max(0.0, grand_total - wallet_used), 2)

            if payable_amount <= 0:
                effective_method = "Wallet" if wallet_used > 0 else "Coupon"
                initial_payment_status = "Paid"
            elif payment_method == "COD":
                effective_method = "COD"
                initial_payment_status = "COD"
            else:
                effective_method = payment_method
                initial_payment_status = "Pending"

            try:
                with transaction.atomic():
                    order = Order.objects.create(
                        user=user,
                        first_name=first_name,
                        last_name=last_name,
                        company=company,
                        address=address,
                        city=city,
                        country=country,
                        zipcode=zipcode,
                        mobile=mobile,
                        email=email,
                        order_note=order_note,
                        total_amount=Decimal(f"{grand_total:.2f}"),
                        coupon_code=applied_coupon_code or "",
                        discount_amount=Decimal(str(discount)),
                        delivery_type=delivery_type,
                        delivery_slot=delivery_slot,
                        delivery_tip=delivery_tip,
                        delivery_instructions=delivery_instructions,
                        wallet_used=Decimal(str(wallet_used)),
                        order_status="Packing",
                        estimated_delivery_at=eta,
                        current_location_note="Packing your fresh order at Fruitables Hub, Samudra Complex, C.G Road, Ahmedabad",
                        payment_method=effective_method,
                        payment_status=initial_payment_status,
                        idempotency_key=idempotency_key,
                    )
            except IntegrityError:
                if idempotency_key:
                    existing = Order.objects.filter(idempotency_key=idempotency_key, user_id=user_id).first()
                    if existing:
                        rem_payable = max(
                            0.0,
                            round(float(existing.total_amount or 0) - float(existing.wallet_used or 0), 2),
                        )
                        return {
                            "created": False,
                            "order": existing,
                            "user": user,
                            "payable_amount": rem_payable,
                            "effective_method": existing.payment_method,
                            "applied_coupon_code": existing.coupon_code,
                            "cleared_stale_id": cleared_stale_id,
                        }
                raise

            OrderItem.objects.bulk_create([
                OrderItem(
                    order=order,
                    user=user,
                    product=item["product"],
                    product_name=item["name"],
                    variant_label=item["variant_label"],
                    product_price=Decimal(str(item["price"])),
                    quantity=item["quantity"],
                    total_price=Decimal(str(item["total"])),
                )
                for item in cart_items
            ])

            # Deduct locked product stock atomically with non-negative SQL guard
            for pid in sorted_pids:
                req_qty = qty_by_product[pid]
                prod = locked_prods[pid]
                updated = new_products.objects.filter(id=pid, stock_qty__gte=req_qty).update(
                    stock_qty=F("stock_qty") - req_qty
                )
                if not updated:
                    raise _CheckoutError(
                        f"Sorry, requested quantity for {prod.products_name} is not available.",
                        status=400,
                    )

            if wallet_used > 0:
                user.wallet_balance = max(Decimal("0.00"), user.wallet_balance - Decimal(str(wallet_used)))
                user.save(update_fields=["wallet_balance"])
                WalletTransaction.objects.create(
                    user=user,
                    amount=Decimal(str(wallet_used)),
                    tx_type="DEBIT",
                    description=f"Used for Order #{order.id}",
                    order=order,
                )

            if payable_amount <= 0 or effective_method == "COD":
                schedule_powerbi_order_event(order.id, "ORDER_PLACED")

            # Optional: save checkout address into user's SavedAddress book (strict max 4, never blocks order)
            if request.POST.get("save_address_on_order") in ("1", "true", "on", "yes"):
                save_label = (request.POST.get("save_address_label") or "Home").strip().title()
                if save_label not in ("Home", "Office", "Other"):
                    save_label = "Other"
                already_saved = SavedAddress.objects.filter(
                    user_id=user_id,
                    address__iexact=address,
                    city__iexact=city,
                    zipcode__iexact=zipcode,
                ).exists()
                if not already_saved and SavedAddress.objects.filter(user_id=user_id).count() < SavedAddress.MAX_PER_USER:
                    SavedAddress.objects.create(
                        user_id=user_id,
                        label=save_label,
                        first_name=first_name,
                        last_name=last_name,
                        company=company,
                        address=address,
                        city=city,
                        zipcode=zipcode,
                        country=country,
                        mobile=mobile,
                        email=email,
                    )

            return {
                "created": True,
                "order": order,
                "user": user,
                "payable_amount": payable_amount,
                "effective_method": effective_method,
                "applied_coupon_code": applied_coupon_code,
                "cleared_stale_id": cleared_stale_id,
            }

    try:
        with admit_checkout():
            outcome = run_with_db_retry(_run_checkout_tx)
    except _CheckoutError as exc:
        return JsonResponse({"error": exc.message}, status=exc.status)
    except QueueBusyError:
        return busy_json_response()

    if outcome["cleared_stale_id"]:
        tokens = request.session.get("pending_pay_tokens", {})
        tokens.pop(str(outcome["cleared_stale_id"]), None)
        request.session["pending_pay_tokens"] = tokens
        if request.session.get("pending_order_id") == outcome["cleared_stale_id"]:
            request.session.pop("pending_order_id", None)
        request.session.modified = True

    order = outcome["order"]
    user = outcome["user"]
    payable_amount = outcome["payable_amount"]
    effective_method = outcome["effective_method"]
    applied_coupon_code = outcome["applied_coupon_code"]

    if payable_amount <= 0 or effective_method == "COD" or order.payment_status in ("COD", "Paid"):
        _clear_user_cart(request, user_id)
        _bump_catalog_cache()
        if outcome["created"]:
            if effective_method == "Wallet":
                msg = f"Order #{order.id} paid via Fruitables Wallet!"
            elif effective_method == "Coupon":
                msg = f"Order #{order.id} placed free with coupon {applied_coupon_code or ''}!"
            else:
                msg = f"Order #{order.id} placed successfully via Cash on Delivery!"
            messages.success(request, msg)
        return JsonResponse({
            "status": "cod_success",
            "order_id": order.id,
            "redirect_url": reverse("track_order", args=[order.id]),
        })

    tokens = request.session.get("pending_pay_tokens", {})
    pay_token = tokens.get(str(order.id)) or secrets.token_urlsafe(18)
    tokens[str(order.id)] = pay_token
    request.session["pending_pay_tokens"] = tokens
    request.session["pending_order_id"] = order.id
    request.session.modified = True

    return JsonResponse({
        "status": "online",
        "order_id": order.id,
        "pay_token": pay_token,
        "razorpay_key": settings.RAZORPAY_KEY_ID,
        "amount": int(round(payable_amount * 100)),
        "display_amount": f"{payable_amount:.2f}",
        "name": user.name or order.first_name,
        "email": user.email or order.email,
    })


@require_POST
def payment_success(request):
    user_id = request.session.get("user_id")
    if not user_id:
        if _is_ajax(request):
            return JsonResponse({"status": "login_required", "message": "Please log in."}, status=401)
        return redirect("login")

    order_id = (request.POST.get("order_id") or "").strip()
    pay_token = (request.POST.get("pt") or "").strip()
    rzp_payment_id = (request.POST.get("razorpay_payment_id") or "").strip()
    rzp_order_id = (request.POST.get("razorpay_order_id") or "").strip()
    rzp_signature = (request.POST.get("razorpay_signature") or "").strip()
    tokens = request.session.get("pending_pay_tokens", {})

    if not order_id or not order_id.isdigit():
        if _is_ajax(request):
            return JsonResponse({"status": "error", "message": "Invalid payment order reference."}, status=400)
        messages.error(request, "Invalid payment order reference.")
        return redirect("profile")

    oid_int = int(order_id)
    oid_str = str(oid_int)
    expected_token = tokens.get(oid_str)

    # Strictly require BOTH a valid per-order session token AND a Razorpay payment reference
    token_valid = bool(pay_token and expected_token and secrets.compare_digest(pay_token, expected_token))
    payment_ref_valid = bool(rzp_payment_id and len(rzp_payment_id) >= 6)

    if settings.RAZORPAY_KEY_SECRET:
        if not (rzp_order_id and rzp_signature):
            payment_ref_valid = False
        else:
            expected_sig = hmac.new(
                settings.RAZORPAY_KEY_SECRET.encode("utf-8"),
                f"{rzp_order_id}|{rzp_payment_id}".encode("utf-8"),
                hashlib.sha256,
            ).hexdigest()
            payment_ref_valid = payment_ref_valid and secrets.compare_digest(expected_sig, rzp_signature)

    if not token_valid or not payment_ref_valid:
        if _is_ajax(request):
            return JsonResponse({"status": "error", "message": "Invalid or expired payment confirmation."}, status=403)
        messages.error(request, "Invalid or expired payment confirmation.")
        return redirect("profile")

    def _complete_payment():
        with transaction.atomic():
            order = (
                Order.objects.select_for_update()
                .filter(id=oid_int, user_id=user_id, payment_status="Pending")
                .first()
            )
            if not order:
                return None

            order.payment_status = "Paid"
            order.razorpay_payment_id = rzp_payment_id
            order.save(update_fields=["payment_status", "razorpay_payment_id"])
            schedule_powerbi_order_event(order.id, "PAYMENT_PAID")
            return order

    try:
        with admit_checkout():
            order = run_with_db_retry(_complete_payment)
    except QueueBusyError:
        if _is_ajax(request):
            return busy_json_response()
        messages.error(request, "High traffic right now. Please try confirming payment again.")
        return redirect("profile")

    if not order:
        if _is_ajax(request):
            return JsonResponse({"status": "error", "message": "Invalid or expired payment confirmation."}, status=403)
        messages.error(request, "Invalid or expired payment confirmation.")
        return redirect("profile")

    tokens.pop(oid_str, None)
    request.session["pending_pay_tokens"] = tokens
    if request.session.get("pending_order_id") == oid_int:
        request.session.pop("pending_order_id", None)
    _clear_user_cart(request, user_id)

    messages.success(request, "Payment successful! Track your live delivery below.")
    if _is_ajax(request):
        return JsonResponse({
            "status": "paid",
            "redirect_url": reverse("track_order", args=[oid_int]),
        })
    return redirect("track_order", order_id=oid_int)


@require_POST
def cancel_pending_payment(request, order_id):
    """Discard unpaid draft order and restore stock/wallet if user cancels online payment popup."""
    user_id = request.session.get("user_id")
    if not user_id:
        return JsonResponse({"status": "login_required"}, status=401)

    def _cancel_pending_tx():
        with transaction.atomic():
            user = app_user.objects.select_for_update().get(id=user_id)
            order = (
                Order.objects.select_for_update()
                .filter(id=order_id, user_id=user_id, payment_status="Pending")
                .first()
            )
            if not order:
                return None
            oid = order.id
            _restore_order_stock_and_wallet(order, user_id, locked_user=user)
            order.delete()
            return oid

    try:
        with admit_checkout():
            deleted_oid = run_with_db_retry(_cancel_pending_tx)
    except QueueBusyError:
        return busy_json_response()

    if deleted_oid:
        tokens = request.session.get("pending_pay_tokens", {})
        tokens.pop(str(deleted_oid), None)
        request.session["pending_pay_tokens"] = tokens
        if request.session.get("pending_order_id") == deleted_oid:
            request.session.pop("pending_order_id", None)
        request.session.modified = True
    return JsonResponse({"status": "cancelled"})


RECENT_ORDERS_DISPLAY_LIMIT = 4
REFUNDS_DISPLAY_LIMIT = 5


def _get_recent_user_orders(user_id, limit=RECENT_ORDERS_DISPLAY_LIMIT):
    """Return latest `limit` orders for a user with live tracking statuses synced."""
    qs = Order.objects.filter(user_id=user_id).order_by("-created_at", "-id")
    total_count = qs.count()
    valid_spent_qs = qs.exclude(order_status="Cancelled").exclude(payment_status__in=["Cancelled", "Pending"])
    total_spent = valid_spent_qs.aggregate(total=Sum("total_amount"))["total"] or 0
    recent = list(qs.prefetch_related("items__product")[:limit])
    for o in recent:
        _sync_live_order_progress(o)
    return recent, total_count, total_spent


def _sync_live_order_progress(order):
    """Advance paid/COD Instant & Scheduled orders along: Packing -> Packed -> Out for Delivery -> Delivered."""
    if order.order_status in ("Delivered", "Cancelled") or order.payment_status == "Cancelled":
        return order

    # Never auto-deliver an unpaid Online payment draft
    if (order.payment_method or "").strip().lower() in ONLINE_PAYMENT_METHODS and (order.payment_status or "").strip().lower() == "pending":
        return order

    stage_rank = {
        "Order Placed": 0,
        "Packing": 0,
        "Packed": 1,
        "Out for Delivery": 2,
        "Delivered": 3,
    }
    current_rank = stage_rank.get(order.order_status or "Packing", 0)
    now = timezone.now()

    if order.delivery_type == "Instant":
        elapsed_secs = max(0, int((now - order.created_at).total_seconds()))
        if elapsed_secs >= 540:
            time_rank = 3
        elif elapsed_secs >= 240:
            time_rank = 2
        elif elapsed_secs >= 180:
            time_rank = 1
        else:
            time_rank = 0
    elif order.estimated_delivery_at:
        remaining_secs = (order.estimated_delivery_at - now).total_seconds()
        if remaining_secs <= 0:
            time_rank = 3
        elif remaining_secs <= 1500:
            time_rank = 2
        elif remaining_secs <= 2700:
            time_rank = 1
        else:
            time_rank = 0
    else:
        time_rank = 0

    target_rank = max(current_rank, time_rank)
    rank_to_status = {0: "Packing", 1: "Packed", 2: "Out for Delivery", 3: "Delivered"}
    target_status = rank_to_status[target_rank]

    if target_status != order.order_status:
        order.order_status = target_status
        if target_status == "Packed":
            order.current_location_note = "Order Packed! Handing over to delivery partner at Fruitables Hub"
        elif target_status == "Out for Delivery":
            order.current_location_note = (
                f"Left the store! {order.delivery_partner_name} is on the way to {order.address}, {order.city}"
            )
        elif target_status == "Delivered":
            order.current_location_note = f"Delivered to your location ({order.address}, {order.city})"
        order.save(update_fields=["order_status", "current_location_note"])
        if target_status == "Delivered":
            schedule_powerbi_order_event(order.id, "ORDER_DELIVERED")
    return order


def _build_tracking_payload(order):
    _sync_live_order_progress(order)
    stages = ["Packing", "Packed", "Out for Delivery", "Delivered"]
    status = order.order_status or "Packing"
    if status == "Order Placed":
        status = "Packing"

    if status == "Cancelled" or order.payment_status == "Cancelled":
        step_index = -1
        eta_text = "Order Cancelled"
        location = "Order cancelled"
        is_delivered = False
    else:
        try:
            step_index = stages.index(status)
        except ValueError:
            step_index = 0

        is_delivered = (status == "Delivered")
        if is_delivered:
            eta_text = "Delivered!"
        elif order.delivery_type == "Instant":
            elapsed_secs = max(0, int((timezone.now() - order.created_at).total_seconds()))
            if step_index == 0:
                rem = max(1, (180 - elapsed_secs + 59) // 60)
                eta_text = f"Packing now (~{rem} min to pack) • Arrives in ~9 mins"
            elif step_index == 1:
                eta_text = "Packed! Leaving store shortly • Arrives in ~5 mins"
            elif step_index == 2:
                rem = max(1, (540 - elapsed_secs + 59) // 60)
                eta_text = f"Left the store! Reaches your location in ~{rem} min(s)"
            else:
                eta_text = "Arriving shortly"
        elif order.estimated_delivery_at:
            eta_text = f"Scheduled by {timezone.localtime(order.estimated_delivery_at).strftime('%d %b, %I:%M %p')}"
        else:
            eta_text = order.delivery_slot or "Arriving shortly"

        default_locations = {
            0: "Packing your fresh items at Fruitables Hub, Samudra Complex, C.G Road",
            1: "Order Packed! Ready for dispatch from Fruitables Hub",
            2: f"Left the store with {order.delivery_partner_name} heading to {order.city}",
            3: f"Delivered at {order.address}, {order.city}",
        }
        location = order.current_location_note or default_locations.get(step_index, default_locations[0])

    return {
        "order_status": status,
        "step_index": step_index,
        "is_delivered": is_delivered,
        "eta_text": eta_text,
        "current_location_note": location,
        "can_edit_address": order.can_edit_address,
        "delivery_partner_name": order.delivery_partner_name,
        "delivery_partner_phone": order.delivery_partner_phone,
        "address": order.address,
        "city": order.city,
        "zipcode": order.zipcode,
        "mobile": order.mobile,
    }


def track_order(request, order_id):
    user_id = request.session.get("user_id")
    if not user_id:
        return redirect("login")

    order = get_object_or_404(
        Order.objects.prefetch_related("items__product"),
        id=order_id,
        user_id=user_id,
    )
    tracking = _build_tracking_payload(order)

    return render(
        request,
        "track_order.html",
        {
            "order": order,
            "tracking": tracking,
        },
    )


def track_order_api(request, order_id):
    user_id = request.session.get("user_id")
    if not user_id:
        return JsonResponse({"error": "login_required"}, status=401)

    order = get_object_or_404(Order, id=order_id, user_id=user_id)
    return JsonResponse(_build_tracking_payload(order))


def download_order_pdf(request, order_id):
    """Stream an invoice/receipt PDF for an order owned by the logged-in user."""
    user_id = request.session.get("user_id")
    if not user_id:
        return redirect("login")

    order = get_object_or_404(
        Order.objects.prefetch_related("items__product"),
        id=order_id,
        user_id=user_id,
    )
    _sync_live_order_progress(order)
    pdf_bytes = generate_order_invoice_pdf(order)
    response = HttpResponse(pdf_bytes, content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="Fruitables_Order_{order.id}.pdf"'
    response["X-Content-Type-Options"] = "nosniff"
    return response


@require_POST
def update_order_address(request, order_id):
    user_id = request.session.get("user_id")
    if not user_id:
        if _is_ajax(request):
            return JsonResponse({"status": "login_required"}, status=401)
        return redirect("login")

    order = get_object_or_404(Order, id=order_id, user_id=user_id)
    _sync_live_order_progress(order)

    if not order.can_edit_address:
        msg = "Delivery partner has already left the store. Address cannot be changed after 'Out for Delivery'."
        if _is_ajax(request):
            return JsonResponse({"status": "error", "message": msg}, status=400)
        messages.error(request, msg)
        return redirect("track_order", order_id=order.id)

    address = request.POST.get("address", "").strip()
    city = request.POST.get("city", "").strip()
    zipcode = request.POST.get("zipcode", "").strip()
    mobile = request.POST.get("mobile", "").strip()

    if not address or not city or not zipcode or not mobile:
        msg = "Address, City, Zipcode, and Mobile are required."
        if _is_ajax(request):
            return JsonResponse({"status": "error", "message": msg}, status=400)
        messages.error(request, msg)
        return redirect("track_order", order_id=order.id)

    if not _is_valid_phone(mobile):
        msg = "Please enter a valid 10-digit mobile number."
        if _is_ajax(request):
            return JsonResponse({"status": "error", "message": msg}, status=400)
        messages.error(request, msg)
        return redirect("track_order", order_id=order.id)

    order.address = address
    order.city = city
    order.zipcode = zipcode
    order.mobile = mobile
    order.save()
    if _is_ajax(request):
        return JsonResponse({
            "status": "updated",
            "message": "Delivery address updated successfully!",
            "address": order.address,
            "city": order.city,
            "zipcode": order.zipcode,
            "mobile": order.mobile,
        })
    messages.success(request, "Delivery address updated successfully before dispatch!")
    return redirect("track_order", order_id=order.id)


def notfound(request):
    return render(request, "404.html", status=404)


def custom_404(request, exception=None):
    return render(request, "404.html", status=404)


def custom_500(request):
    return render(request, "404.html", {"is_server_error": True}, status=500)


def testimonial(request):
    page_num = _parse_positive_int(request.GET.get("page")) or 1
    ctx = _build_testimonials_context(page_num=page_num)
    return render(request, "testimonial.html", ctx)


def testimonials_api(request):
    """AJAX JSON pagination, search & rating filter across all active testimonials."""
    from django.templatetags.static import static as static_url

    page_num = _parse_positive_int(request.GET.get("page")) or 1
    per_page = _parse_positive_int(request.GET.get("per_page")) or 12
    per_page = max(1, min(per_page, 50))

    raw_rating = (request.GET.get("rating") or "").strip()
    rating_filter = int(raw_rating) if raw_rating in ("4", "5") else None
    query = (request.GET.get("q") or "").strip()

    t_cache_key = None
    if not query:
        t_cache_key = f"fruitables_testimonials_v1_{page_num}_{per_page}_{rating_filter or 'all'}"
        cached_payload = cache.get(t_cache_key)
        if cached_payload is not None:
            resp = JsonResponse(cached_payload)
            resp["Cache-Control"] = "public, max-age=30, s-maxage=60, stale-while-revalidate=120"
            return resp

    ctx = _build_testimonials_context(
        page_num=page_num,
        per_page=per_page,
        rating_filter=rating_filter,
        query=query,
    )
    page_obj = ctx["testimonials_page"]
    items = []
    for t in page_obj.object_list:
        items.append({
            "id": t.id,
            "customer_name": t.customer_name,
            "role_location": t.role_location,
            "quote": t.quote,
            "rating": t.rating,
            "product_tag": t.product_tag,
            "avatar_url": static_url(t.avatar_img) if t.avatar_img else "",
            "initials": t.initials,
            "avatar_style": t.avatar_style,
        })

    payload = {
        "total": ctx["total_testimonials"],
        "five_star_count": ctx["five_star_count"],
        "four_star_count": ctx["four_star_count"],
        "filtered_total": page_obj.paginator.count,
        "page": page_obj.number,
        "num_pages": page_obj.paginator.num_pages,
        "start_index": page_obj.start_index() if page_obj.paginator.count else 0,
        "end_index": page_obj.end_index() if page_obj.paginator.count else 0,
        "has_prev": page_obj.has_previous(),
        "has_next": page_obj.has_next(),
        "items": items,
    }
    if t_cache_key:
        cache.set(t_cache_key, payload, timeout=60)
    resp = JsonResponse(payload)
    if not query:
        resp["Cache-Control"] = "public, max-age=30, s-maxage=60, stale-while-revalidate=120"
    return resp


def privacy_policy(request):
    return render(request, "privacy_policy.html")


def terms_of_use(request):
    return render(request, "terms_of_use.html")


def all_orders(request):
    """Dedicated standalone page showing all customer orders with filter, search, and pagination."""
    user_id = request.session.get("user_id")
    if not user_id:
        return redirect("login")

    user = get_object_or_404(app_user, id=user_id)
    status_filter = request.GET.get("status", "all").strip().lower()
    search_q = request.GET.get("q", "").strip()

    orders_qs = Order.objects.filter(user_id=user.id).order_by("-created_at", "-id")

    if status_filter == "active":
        orders_qs = orders_qs.exclude(order_status__in=["Delivered", "Cancelled"]).exclude(payment_status="Cancelled")
    elif status_filter == "delivered":
        orders_qs = orders_qs.filter(order_status="Delivered")
    elif status_filter == "cancelled":
        orders_qs = orders_qs.filter(Q(order_status="Cancelled") | Q(payment_status="Cancelled"))

    if search_q:
        clean_q = search_q.lstrip("#")
        q_filter = (
            Q(items__product_name__icontains=search_q)
            | Q(address__icontains=search_q)
            | Q(city__icontains=search_q)
        )
        if clean_q.isdigit():
            q_filter |= Q(id=int(clean_q))
        orders_qs = orders_qs.filter(q_filter).distinct()

    paginator = Paginator(orders_qs.prefetch_related("items__product"), 10)
    page_number = request.GET.get("page", 1)
    page_obj = paginator.get_page(page_number)
    show_page = paginator.get_elided_page_range(page_obj.number, on_each_side=1, on_ends=1)
    for o in page_obj:
        _sync_live_order_progress(o)

    query_params = request.GET.copy()
    if "page" in query_params:
        query_params.pop("page")

    return render(
        request,
        "all_orders.html",
        {
            "user": user,
            "page_obj": page_obj,
            "show_page": show_page,
            "orders": page_obj.object_list,
            "total_matching": paginator.count,
            "status_filter": status_filter,
            "search_q": search_q,
            "query_params": query_params.urlencode(),
        },
    )


def refunds(request):
    user_id = request.session.get("user_id")
    orders = []
    total_orders = 0
    wallet_balance = 0
    focused_order_id = None
    if user_id:
        orders, total_orders, _ = _get_recent_user_orders(user_id, limit=REFUNDS_DISPLAY_LIMIT)
        raw_order_id = (request.GET.get("order_id") or "").strip()
        if raw_order_id.isdigit():
            focused = (
                Order.objects.filter(id=int(raw_order_id), user_id=user_id)
                .prefetch_related("items__product")
                .first()
            )
            if focused:
                _sync_live_order_progress(focused)
                focused_order_id = focused.id
                orders = [focused] + [o for o in orders if o.id != focused.id][: REFUNDS_DISPLAY_LIMIT - 1]
        wallet_balance = (
            app_user.objects.filter(id=user_id).values_list("wallet_balance", flat=True).first() or 0
        )
    return render(
        request,
        "refunds.html",
        {
            "orders": orders,
            "total_orders": total_orders,
            "hidden_orders_count": max(0, total_orders - len(orders)),
            "focused_order_id": focused_order_id,
            "is_logged_in": bool(user_id),
            "wallet_balance": wallet_balance,
        },
    )


def refunds_all(request):
    """Dedicated page showing remaining older orders beyond the latest 5 (and all-orders view) with Cancel/Refund actions."""
    user_id = request.session.get("user_id")
    if not user_id:
        return redirect("login")

    base_qs = Order.objects.filter(user_id=user_id).order_by("-created_at", "-id")
    total_orders = base_qs.count()
    remaining_count = max(0, total_orders - REFUNDS_DISPLAY_LIMIT)
    default_view = "remaining" if total_orders > REFUNDS_DISPLAY_LIMIT else "all"
    view_mode = (request.GET.get("view") or default_view).strip().lower()
    if view_mode not in ("remaining", "all"):
        view_mode = default_view

    for pending_order in base_qs.exclude(order_status__in=["Delivered", "Cancelled"]).exclude(payment_status="Cancelled"):
        _sync_live_order_progress(pending_order)

    if view_mode == "remaining" and total_orders > REFUNDS_DISPLAY_LIMIT:
        top_ids = list(base_qs.values_list("id", flat=True)[:REFUNDS_DISPLAY_LIMIT])
        orders_qs = base_qs.exclude(id__in=top_ids)
    else:
        view_mode = "all"
        orders_qs = base_qs

    status_filter = (request.GET.get("status") or "all").strip().lower()
    if status_filter == "active":
        orders_qs = orders_qs.exclude(order_status__in=["Delivered", "Cancelled"]).exclude(payment_status="Cancelled")
    elif status_filter == "cancelled":
        orders_qs = orders_qs.filter(Q(order_status="Cancelled") | Q(payment_status="Cancelled"))
    else:
        status_filter = "all"

    paginator = Paginator(orders_qs.prefetch_related("items__product"), 10)
    page_obj = paginator.get_page(request.GET.get("page", 1))
    show_page = paginator.get_elided_page_range(page_obj.number, on_each_side=1, on_ends=1)

    query_params = request.GET.copy()
    if "page" in query_params:
        query_params.pop("page")

    wallet_balance = (
        app_user.objects.filter(id=user_id).values_list("wallet_balance", flat=True).first() or 0
    )

    return render(
        request,
        "refunds_all.html",
        {
            "orders": page_obj.object_list,
            "page_obj": page_obj,
            "show_page": show_page,
            "total_orders": total_orders,
            "remaining_count": remaining_count,
            "total_matching": paginator.count,
            "view_mode": view_mode,
            "status_filter": status_filter,
            "query_params": query_params.urlencode(),
            "wallet_balance": wallet_balance,
        },
    )


def _post_cancel_redirect(request, order_id):
    cancel_next = (request.POST.get("next") or "").strip()
    if cancel_next == "refunds_all":
        view_param = "all" if (request.POST.get("view") or "").strip().lower() == "all" else "remaining"
        return redirect(f"{reverse('refunds_all')}?view={view_param}")
    return redirect(f"{reverse('refunds')}?order_id={order_id}")


@require_POST
def cancel_order(request, order_id):
    user_id = request.session.get("user_id")
    if not user_id:
        return redirect("login")

    now = timezone.now()
    refund_destination = request.POST.get("refund_destination", "bank")
    reason = request.POST.get("reason", "").strip()

    def _run_cancel_tx():
        with transaction.atomic():
            user = app_user.objects.select_for_update().get(id=user_id)
            order = get_object_or_404(Order.objects.select_for_update(), id=order_id, user_id=user_id)
            _sync_live_order_progress(order)

            if order.order_status == "Delivered":
                return (
                    order.id,
                    "error",
                    f"Order #{order.id} has already been delivered and cannot be cancelled.",
                )

            if order.payment_status == "Cancelled" or order.cancelled_at is not None:
                return (order.id, "info", f"Order #{order.id} is already cancelled.")

            original_payment_status = (order.payment_status or "").strip().lower()
            original_method_upper = (order.payment_method or "").strip().upper()

            order.cancelled_at = now
            order.cancellation_reason = reason
            order.payment_status = "Cancelled"
            order.order_status = "Cancelled"
            order.current_location_note = "Order cancelled by customer"

            # Restore locked product stock in ascending product ID order (capped at daily max_stock)
            product_ids = sorted({item.product_id for item in order.items.all() if item.product_id})
            if product_ids:
                locked_prods = {
                    p.id: p
                    for p in new_products.objects.select_for_update().filter(id__in=product_ids).order_by("id")
                }
                for item in order.items.all():
                    prod = locked_prods.get(item.product_id)
                    if prod:
                        cap = prod.max_stock or 500
                        prod.stock_qty = min(cap, prod.stock_qty + item.quantity)
                        prod.save(update_fields=["stock_qty"])

            wallet_portion = float(order.wallet_used or 0)
            is_free_coupon_order = original_method_upper == "COUPON" and float(order.total_amount) <= 0
            is_non_cod = original_method_upper not in ("COD", "COUPON")
            is_actually_paid_online = is_non_cod and original_payment_status == "paid"

            if is_free_coupon_order:
                order.refund_status = "No Refund Needed (Free / Coupon Order)"
                order.refund_deadline = None
                order.save()
                notice = ("info", f"Order #{order.id} (₹0 Coupon order) cancelled.")
            elif is_actually_paid_online:
                if refund_destination == "wallet" or order.payment_method == "Wallet":
                    refund_amt = Decimal(str(order.total_amount))
                    user.wallet_balance += refund_amt
                    user.save(update_fields=["wallet_balance"])
                    WalletTransaction.objects.create(
                        user=user,
                        amount=refund_amt,
                        tx_type="CREDIT",
                        description=f"Instant refund for cancelled Order #{order.id}",
                        order=order,
                    )
                    order.refund_status = "Credited to Fruitables Wallet (Instant)"
                    order.refund_deadline = None
                    order.save()
                    notice = (
                        "success",
                        f"Order #{order.id} cancelled. ₹{order.total_amount} has been instantly credited to your Fruitables Wallet!",
                    )
                else:
                    if wallet_portion > 0:
                        user.wallet_balance += Decimal(str(wallet_portion))
                        user.save(update_fields=["wallet_balance"])
                        WalletTransaction.objects.create(
                            user=user,
                            amount=Decimal(str(wallet_portion)),
                            tx_type="CREDIT",
                            description=f"Wallet portion refunded for cancelled Order #{order.id}",
                            order=order,
                        )
                    bank_refund_amt = max(0.0, round(float(order.total_amount) - wallet_portion, 2))
                    order.refund_status = "Refund Initiated (Within 30 Days)"
                    order.refund_deadline = now + timedelta(days=30)
                    order.save()
                    notice = (
                        "success",
                        f"Order #{order.id} cancelled. Your ₹{bank_refund_amt} payment ({order.payment_method}) will be refunded within 30 days (by {order.refund_deadline.strftime('%d %b %Y')}).",
                    )
            elif is_non_cod and original_payment_status == "pending":
                # Never give free wallet/bank refunds for unpaid Pending drafts; only restore wallet_used if deducted
                if wallet_portion > 0:
                    user.wallet_balance += Decimal(str(wallet_portion))
                    user.save(update_fields=["wallet_balance"])
                    WalletTransaction.objects.create(
                        user=user,
                        amount=Decimal(str(wallet_portion)),
                        tx_type="CREDIT",
                        description=f"Restored wallet from cancelled unpaid Order #{order.id}",
                        order=order,
                    )
                order.refund_status = "Unpaid Draft Cancelled (No Charge)"
                order.refund_deadline = None
                order.save()
                notice = (
                    "info",
                    f"Unpaid Order #{order.id} cancelled. No online charge was collected.",
                )
            else:
                if wallet_portion > 0:
                    user.wallet_balance += Decimal(str(wallet_portion))
                    user.save(update_fields=["wallet_balance"])
                    WalletTransaction.objects.create(
                        user=user,
                        amount=Decimal(str(wallet_portion)),
                        tx_type="CREDIT",
                        description=f"Wallet refund for cancelled COD Order #{order.id}",
                        order=order,
                    )
                    order.refund_status = f"₹{wallet_portion} Wallet Refunded (COD Cancelled)"
                else:
                    order.refund_status = "No Refund Needed (COD)"
                order.refund_deadline = None
                order.save()
                notice = (
                    "info",
                    f"Order #{order.id} (Cash on Delivery) cancelled. No online refund is required.",
                )

            schedule_powerbi_order_event(order.id, "ORDER_CANCELLED")
            return (order.id, notice[0], notice[1])

    try:
        with admit_checkout():
            cancel_oid, msg_level, msg_text = run_with_db_retry(_run_cancel_tx)
    except QueueBusyError:
        messages.error(request, "Server is busy processing orders right now. Please try cancelling again.")
        return _post_cancel_redirect(request, order_id)

    getattr(messages, msg_level)(request, msg_text)
    return _post_cancel_redirect(request, cancel_oid)


# ---------------------------------------------------------------------------
# Power BI Analytics Feeds & Live Admin Operations Dashboard
# ---------------------------------------------------------------------------

def _is_powerbi_or_staff_authorized(request):
    if request.user.is_authenticated and request.user.is_staff:
        return True
    expected_key = (getattr(settings, "POWERBI_API_KEY", "") or "").strip()
    if not expected_key:
        return False
    provided = (request.headers.get("X-PBI-API-Key") or "").strip()
    if not provided:
        auth_header = (request.headers.get("Authorization") or "").strip()
        if auth_header.lower().startswith("bearer "):
            provided = auth_header[7:].strip()
    return bool(provided and secrets.compare_digest(provided, expected_key))


def powerbi_orders_feed(request):
    """Secured flat JSON array of orders for Power BI Web Connector & live dashboards."""
    if not _is_powerbi_or_staff_authorized(request):
        return JsonResponse({"error": "Unauthorized"}, status=401)

    include_pending = request.GET.get("include_pending") in ("1", "true", "yes")
    qs = Order.objects.prefetch_related("items__product__category").order_by("-created_at", "-id")
    if not include_pending:
        qs = qs.exclude(_pending_online_draft_q())

    raw_limit = (request.GET.get("limit") or "").strip()
    limit = max(1, min(5000, int(raw_limit))) if raw_limit.isdigit() else 1000
    orders = list(qs[:limit])
    for o in orders:
        if o.order_status not in ("Delivered", "Cancelled") and o.payment_status != "Cancelled":
            _sync_live_order_progress(o)

    rows = [build_order_analytics_row(o) for o in orders]
    return JsonResponse(rows, safe=False)


def powerbi_order_items_feed(request):
    """Secured flat JSON array of order items for Power BI item-level reporting."""
    if not _is_powerbi_or_staff_authorized(request):
        return JsonResponse({"error": "Unauthorized"}, status=401)

    include_pending = request.GET.get("include_pending") in ("1", "true", "yes")
    qs = OrderItem.objects.select_related("order", "product__category").order_by("-purchased_at", "-id")
    if not include_pending:
        qs = qs.exclude(
            Q(order__payment_status__iexact="Pending")
            & (
                Q(order__payment_method__iexact="Online")
                | Q(order__payment_method__iexact="Online (UPI)")
                | Q(order__payment_method__iexact="Card")
                | Q(order__payment_method__iexact="Net Banking")
                | Q(order__payment_method__iexact="Pay Later")
            )
        )

    raw_limit = (request.GET.get("limit") or "").strip()
    limit = max(1, min(5000, int(raw_limit))) if raw_limit.isdigit() else 1000
    items = list(qs[:limit])
    for item in items:
        if item.order.order_status not in ("Delivered", "Cancelled") and item.order.payment_status != "Cancelled":
            _sync_live_order_progress(item.order)

    rows = build_order_item_analytics_rows(items)
    return JsonResponse(rows, safe=False)


def powerbi_summary_api(request):
    """Real-time KPI, status/payment breakdown, timeline, and live order/cancel feed JSON."""
    if not _is_powerbi_or_staff_authorized(request):
        return JsonResponse({"error": "Unauthorized"}, status=401)
    payload = build_powerbi_summary_payload(sync_progress_fn=_sync_live_order_progress)
    return JsonResponse(payload)


def admin_live_dashboard(request):
    """Staff-only Live Order & Cancellation Dashboard (with Power BI sync & embed support)."""
    if not (request.user.is_authenticated and request.user.is_staff):
        return redirect(f"{reverse('admin:login')}?next={reverse('admin_live_dashboard')}")

    snapshot = build_powerbi_summary_payload(sync_progress_fn=_sync_live_order_progress)
    raw_embed = (getattr(settings, "POWERBI_EMBED_URL", "") or "").strip()
    safe_embed = raw_embed if raw_embed.startswith("https://app.powerbi.com/") else ""
    bot_review_count = BotQuestionLog.objects.filter(needs_review=True).count()
    recent_bot_logs = BotQuestionLog.objects.filter(needs_review=True)[:6]

    return render(
        request,
        "admin_live_dashboard.html",
        {
            "snapshot": snapshot,
            "powerbi_embed_url": safe_embed,
            "powerbi_api_configured": bool((getattr(settings, "POWERBI_API_KEY", "") or "").strip()),
            "bot_review_count": bot_review_count,
            "recent_bot_logs": recent_bot_logs,
        },
    )


# ---------------------------------------------------------------------------
# Fruity Virtual Assistant API Endpoints
# ---------------------------------------------------------------------------

@require_POST
def fruity_bot_chat(request):
    """Handle interactive Fruity virtual assistant queries & complaint photo attachments."""
    if not request.session.session_key:
        request.session.create()

    message = ""
    preferred_lang = ""
    if request.content_type and "application/json" in request.content_type:
        try:
            body = json.loads(request.body or "{}")
            message = str(body.get("message") or "")
            preferred_lang = str(body.get("preferred_lang") or "")
        except (ValueError, TypeError):
            message = ""
    else:
        message = str(request.POST.get("message") or "")
        preferred_lang = str(request.POST.get("preferred_lang") or "")

    message = message.strip()[:600]
    preferred_lang = preferred_lang.strip().lower()
    uploaded_photo = request.FILES.get("photo")
    if uploaded_photo:
        img_err = _validate_uploaded_image(uploaded_photo)
        if img_err:
            return JsonResponse({"status": "error", "error": img_err}, status=400)

    payload = process_fruity_message(
        request,
        message,
        uploaded_photo=uploaded_photo,
        preferred_lang=preferred_lang,
    )
    return JsonResponse({"status": "ok", **payload})


@require_POST
def fruity_bot_feedback(request):
    """Store helpful/not-helpful customer feedback scoped to the caller's session or user."""
    try:
        body = json.loads(request.body or "{}")
    except (ValueError, TypeError):
        body = {}

    log_id = _parse_positive_int(body.get("log_id"))
    helpful = body.get("helpful")
    if not log_id or helpful not in (True, False):
        return JsonResponse({"status": "error", "error": "Invalid feedback payload."}, status=400)

    sess_key = (request.session.session_key or "")[:40]
    user_id = request.session.get("user_id")
    owner_q = Q(id=-1)
    if sess_key:
        owner_q |= Q(session_ref=sess_key)
    if user_id:
        owner_q |= Q(user_id=user_id)

    log = BotQuestionLog.objects.filter(owner_q, id=log_id).first()
    if not log:
        return JsonResponse({"status": "error", "error": "Log entry not found."}, status=404)

    log.helpful = bool(helpful)
    if not helpful:
        log.needs_review = True
    log.save(update_fields=["helpful", "needs_review"])
    return JsonResponse({"status": "ok", "helpful": log.helpful})


@require_POST
def fruity_bot_reset(request):
    """Clear Fruity's multi-turn conversation state cleanly."""
    request.session.pop("fruity_state", None)
    return JsonResponse({"status": "ok"})


def fruity_bot_faqs(request):
    """Return active Fruity FAQs dynamically for Help/FAQ UI."""
    data = cache.get("fruitables_bot_faqs_v1")
    if data is None:
        faqs = BotFAQ.objects.filter(is_active=True).order_by("sort_order", "id")
        data = [
            {
                "id": f.id,
                "category": f.category,
                "question_gu": f.question_gu,
                "question_en": f.question_en,
                "answer_gu": f.answer_gu,
                "answer_en": f.answer_en,
            }
            for f in faqs
        ]
        cache.set("fruitables_bot_faqs_v1", data, timeout=300)
    resp = JsonResponse({"faqs": data})
    resp["Cache-Control"] = "public, max-age=60, s-maxage=300, stale-while-revalidate=600"
    return resp

