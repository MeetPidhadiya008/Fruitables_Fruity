from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP
from zoneinfo import ZoneInfo
from django.db import models
from django.db.models import Case, F, PositiveIntegerField, Q, Value, When
from django.utils import timezone


IST_TZ = ZoneInfo("Asia/Kolkata")


def current_refill_cycle_date(now_dt=None):
    """Return the active stock-refill date using a daily 12:05 AM IST cutoff."""
    now_ist = (now_dt or timezone.now()).astimezone(IST_TZ)
    cutoff = now_ist.replace(hour=0, minute=5, second=0, microsecond=0)
    if now_ist >= cutoff:
        return now_ist.date()
    return now_ist.date() - timedelta(days=1)


def refill_daily_stock_if_due(now_dt=None):
    """Top up each product's stock_qty back up to 500 (never above 500) once per daily 12:05 AM IST cycle."""
    cycle_date = current_refill_cycle_date(now_dt)
    target_cap = Case(
        When(max_stock__isnull=True, then=Value(500)),
        When(max_stock__lte=0, then=Value(500)),
        When(max_stock__gte=500, then=Value(500)),
        default=F("max_stock"),
        output_field=PositiveIntegerField(),
    )
    return new_products.objects.filter(
        Q(last_refill_date__isnull=True) | Q(last_refill_date__lt=cycle_date)
    ).update(
        stock_qty=target_cap,
        last_refill_date=cycle_date,
    )

# # Create your models here.
class app_user(models.Model):
    name = models.CharField(max_length=200,null=True,blank=True)
    email = models.EmailField(unique=True,null=True,blank=True)
    phoneno = models.CharField(max_length=20, unique=True,null=True,blank=True)
    password = models.CharField(max_length=128,null=True,blank=True)  # stores hashed password
    profile_image = models.ImageField(upload_to="profile_pics", null=True, blank=True)
    wallet_balance = models.DecimalField(max_digits=10, decimal_places=2, default=0)

    def total_orders_count(self):
        return self.orders.count()

    def wishlist_count(self):
        return self.wishlists.count()

    def cart_items_count(self):
        return CartItem.objects.filter(cart__user=self).aggregate(total=models.Sum("quantity"))["total"] or 0

    def __str__(self):
        return self.email or str(self.id)


class Category(models.Model):
    name = models.CharField(max_length=100)

    _ICON_MAP = {
        "fruits": ("fas fa-apple-alt", "#e63946"),
        "juicy fruits": ("fas fa-lemon", "#f59e0b"),
        "exotic fruits": ("fas fa-crown", "#d97706"),
        "vegetables": ("fas fa-carrot", "#fd7e14"),
        "leafy vegetables": ("fas fa-leaf", "#16a34a"),
        "root vegetables": ("fas fa-seedling", "#854d0e"),
        "herbs": ("fas fa-spa", "#0d9488"),
        "organic products": ("fas fa-check-circle", "#81c408"),
        "fresh products": ("fas fa-shopping-basket", "#2563eb"),
    }

    @property
    def icon_class(self):
        return self._ICON_MAP.get((self.name or "").strip().lower(), ("fas fa-tag", "#81c408"))[0]

    @property
    def icon_color(self):
        return self._ICON_MAP.get((self.name or "").strip().lower(), ("fas fa-tag", "#81c408"))[1]

    def __str__(self):
        return self.name


class Colour_fillter(models.Model):
    colour_name = models.CharField(max_length=100)

    def __str__(self):
        return self.colour_name
    
class size_fillter(models.Model):
    size_name = models.CharField(max_length=100)

    def __str__(self):
        return self.size_name


class new_products(models.Model):
    products_name = models.CharField(max_length=100)
    products_price = models.DecimalField(max_digits=10, decimal_places=2)
    products_image = models.ImageField(upload_to='new_products/')
    products_discription = models.TextField(null=True, blank=True)
    category = models.ForeignKey(
        Category,
        on_delete=models.CASCADE,
        related_name='new_products'
    )
    Colour_fillter=models.ForeignKey(
        Colour_fillter,
        on_delete=models.CASCADE,
        related_name='new_products',
        null=True,
        blank=True

    )

    size_fillter=models.ForeignKey(
        size_fillter,
        on_delete=models.CASCADE,
        related_name='new_products',
        null=True,

        blank=True
    )
    pack_weight = models.CharField(max_length=100, blank=True, default="1 kg")
    season = models.CharField(max_length=120, blank=True, default="")
    SEASON_TAG_CHOICES = (
        ("all_year", "All Year"),
        ("winter", "Winter"),
        ("summer", "Summer"),
        ("monsoon", "Monsoon"),
    )
    season_tag = models.CharField(
        max_length=20,
        choices=SEASON_TAG_CHOICES,
        default="all_year",
        db_index=True,
    )
    is_trending = models.BooleanField(default=False, db_index=True)
    is_bestseller = models.BooleanField(default=False, db_index=True)
    is_featured = models.BooleanField(default=False, db_index=True)
    sales_tag = models.CharField(max_length=40, blank=True, default="")
    harvest_info = models.TextField(blank=True, default="")
    health_benefits = models.TextField(blank=True, default="")
    storage_tip = models.CharField(max_length=255, blank=True, default="")
    stock_qty = models.PositiveIntegerField(default=500)
    max_stock = models.PositiveIntegerField(default=500)
    last_refill_date = models.DateField(null=True, blank=True)
    date=models.DateTimeField(null=True,default=timezone.now)

    MAX_PER_ORDER = 25

    def save(self, *args, **kwargs):
        old_price = None
        if self.pk is not None:
            old_price = (
                new_products.objects.filter(pk=self.pk)
                .values_list("products_price", flat=True)
                .first()
            )
        elif self.last_refill_date is None:
            self.last_refill_date = current_refill_cycle_date()

        super().save(*args, **kwargs)

        if old_price is not None and Decimal(str(old_price)) != Decimal(str(self.products_price)):
            base = Decimal(str(self.products_price))
            scale_map = {
                "250g": (base * Decimal("0.30")).quantize(Decimal("1"), rounding=ROUND_HALF_UP),
                "500g": (base * Decimal("0.55")).quantize(Decimal("1"), rounding=ROUND_HALF_UP),
                "1kg": base.quantize(Decimal("0.01")),
                "1 kg": base.quantize(Decimal("0.01")),
            }
            for pv in self.variants.all():
                key = (pv.label or "").strip().lower()
                if key in scale_map:
                    pv.price = scale_map[key]
                    pv.save(update_fields=["price"])

    @property
    def is_in_stock(self):
        return self.stock_qty > 0

    @property
    def is_low_stock(self):
        return 0 < self.stock_qty <= 5

    @property
    def average_rating(self):
        if hasattr(self, "_prefetched_objects_cache") and "reviews" in self._prefetched_objects_cache:
            revs = self._prefetched_objects_cache["reviews"]
            return round(sum(r.rating for r in revs) / len(revs), 1) if revs else 0
        revs = list(self.reviews.values_list("rating", flat=True))
        return round(sum(revs) / len(revs), 1) if revs else 0

    @property
    def review_count(self):
        if hasattr(self, "_prefetched_objects_cache") and "reviews" in self._prefetched_objects_cache:
            return len(self._prefetched_objects_cache["reviews"])
        return self.reviews.count()

    @property
    def star_slots(self):
        """Return 5 icon states ('full', 'half', 'empty') matching average_rating (supports 4.5 half-stars)."""
        avg = float(self.average_rating or 0)
        slots = []
        for idx in range(1, 6):
            if avg >= idx - 0.15:
                slots.append("full")
            elif avg >= idx - 0.70:
                slots.append("half")
            else:
                slots.append("empty")
        return slots

    def get_variants_list(self):
        db_vars = list(self.variants.all().order_by("price"))
        if db_vars:
            return db_vars
        base = float(self.products_price)
        return [
            {"id": None, "label": "250g", "price": round(base * 0.30, 2), "is_default": False},
            {"id": None, "label": "500g", "price": round(base * 0.55, 2), "is_default": False},
            {"id": None, "label": "1kg", "price": round(base, 2), "is_default": True},
        ]

    @property
    def display_pack_weight(self):
        return self.pack_weight or "1 kg"

    @property
    def default_variant_label(self):
        for v in self.variants.all():
            if v.is_default:
                return v.label
        return self.display_pack_weight

    @property
    def display_season(self):
        if self.season:
            return self.season
        if self.season_tag == "winter":
            return "Winter Harvest"
        if self.season_tag == "summer":
            return "Summer Harvest"
        if self.season_tag == "monsoon":
            return "Monsoon Harvest"
        cat = (self.category.name or "").lower()
        if "herb" in cat:
            return "All Year Round"
        if "vegetable" in cat:
            return "Fresh Seasonal Harvest (Available Year-Round)"
        return "Peak Seasonal Harvest"

    @property
    def display_harvest_info(self):
        if self.harvest_info:
            return self.harvest_info
        return f"Farm-fresh {self.products_name} handpicked at optimal ripeness for natural taste and quality."

    @property
    def display_health_benefits(self):
        if self.health_benefits:
            return self.health_benefits
        return f"Rich in natural vitamins, minerals, and dietary fiber. Ideal for daily meals, fresh salads, and healthy recipes."

    @property
    def display_storage_tip(self):
        if self.storage_tip:
            return self.storage_tip
        return "Store in a cool, dry place or refrigerate for extended freshness."
       
    def __str__(self):
        return self.products_name


class ProductVariant(models.Model):
    product = models.ForeignKey(new_products, on_delete=models.CASCADE, related_name="variants")
    label = models.CharField(max_length=50)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    is_default = models.BooleanField(default=False)

    def __str__(self):
        return f"{self.product.products_name} - {self.label} (₹{self.price})"
    
# ==============================
# CART MODEL
# ==============================
class Cart(models.Model):
    user = models.OneToOneField(
        app_user,
        on_delete=models.CASCADE,
        related_name="cart"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Cart of {self.user.email}"


# ==============================
# CART ITEM MODEL
# ==============================
class CartItem(models.Model):
    cart = models.ForeignKey(
        Cart,
        on_delete=models.CASCADE,
        related_name="items"
    )
    product = models.ForeignKey(
        new_products,
        on_delete=models.CASCADE
    )
    variant_label = models.CharField(max_length=50, blank=True, default="")
    unit_price = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    quantity = models.PositiveIntegerField(default=1)
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["cart", "product", "variant_label"], name="myapp_cartitem_cpv_idx"),
        ]

    @property
    def effective_price(self):
        return self.unit_price if self.unit_price is not None else self.product.products_price

    def total_price(self):
        return self.effective_price * self.quantity

    def __str__(self):
        v = f" [{self.variant_label}]" if self.variant_label else ""
        return f"{self.product.products_name}{v} ({self.quantity})"
    
class Wishlist(models.Model):
    user = models.ForeignKey(app_user, on_delete=models.CASCADE, related_name="wishlists", null=True, blank=True)
    product = models.ForeignKey(new_products, on_delete=models.CASCADE)
    added_at = models.DateTimeField(default=timezone.now)

    class Meta:
        unique_together = ("user", "product")

    def __str__(self):
        user_label = self.user.email if self.user else "Guest"
        return f"{user_label} - {self.product.products_name}"

class Coupon(models.Model):
    user = models.ForeignKey(app_user, on_delete=models.CASCADE, null=True, blank=True)
    name = models.CharField(max_length=30, unique=True)
    description = models.TextField(blank=True, default="")
    min_cart_value = models.PositiveIntegerField(default=0)
    price_off = models.PositiveIntegerField()
    active = models.BooleanField(default=True)
    expiry_date = models.DateField(null=True, blank=True)
    max_uses_per_user = models.PositiveIntegerField(default=0)

    def is_valid_today(self, today=None):
        if not self.active:
            return False
        if self.expiry_date:
            today = today or timezone.localdate()
            if self.expiry_date < today:
                return False
        return True

    def __str__(self):
        return f"{self.name} (₹{self.price_off} off on ₹{self.min_cart_value}+)"
    

class Order(models.Model):
    user = models.ForeignKey(
        app_user,
        on_delete=models.CASCADE,
        related_name="orders"
    )

    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100)
    company = models.CharField(max_length=200, blank=True)
    address = models.TextField()
    city = models.CharField(max_length=100)
    country = models.CharField(max_length=100)
    zipcode = models.CharField(max_length=20)
    mobile = models.CharField(max_length=15)
    email = models.EmailField(db_index=True)

    order_note = models.TextField(blank=True)

    total_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    coupon_code = models.CharField(max_length=30, blank=True, default="")
    discount_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    delivery_type = models.CharField(max_length=30, default="Instant")
    delivery_slot = models.CharField(max_length=60, blank=True, default="Instant (15-20 mins)")
    delivery_tip = models.PositiveIntegerField(default=0)
    delivery_instructions = models.CharField(max_length=255, blank=True, default="")
    wallet_used = models.DecimalField(max_digits=10, decimal_places=2, default=0)

    order_status = models.CharField(max_length=30, default="Packing", db_index=True)
    estimated_delivery_at = models.DateTimeField(null=True, blank=True)
    delivery_partner_name = models.CharField(max_length=100, blank=True, default="Arjun Parmar")
    delivery_partner_phone = models.CharField(max_length=20, blank=True, default="+91 98250 11223")
    current_location_note = models.CharField(
        max_length=255, blank=True, default="Fruitables Hub, Samudra Complex, C.G Road, Ahmedabad"
    )

    payment_method = models.CharField(max_length=40, default="Online", db_index=True)
    payment_status = models.CharField(max_length=30, default="Pending", null=True, blank=True, db_index=True)
    razorpay_payment_id = models.CharField(max_length=100, blank=True, default="")
    refund_status = models.CharField(max_length=60, blank=True, default="")
    cancellation_reason = models.TextField(blank=True, default="")
    cancelled_at = models.DateTimeField(null=True, blank=True)
    refund_deadline = models.DateTimeField(null=True, blank=True)
    idempotency_key = models.CharField(max_length=64, unique=True, null=True, blank=True)

    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        indexes = [
            models.Index(fields=["user", "-created_at", "-id"], name="myapp_order_user_recent_idx"),
            models.Index(fields=["user", "coupon_code"], name="myapp_order_user_coupon_idx"),
        ]

    @property
    def can_edit_address(self):
        return self.order_status in ("Order Placed", "Packing", "Packed")

    @property
    def bank_refundable_amount(self):
        paid_total = Decimal(str(self.total_amount or 0))
        wallet = Decimal(str(self.wallet_used or 0))
        return max(Decimal("0.00"), (paid_total - wallet).quantize(Decimal("0.01")))

    def __str__(self):
        return f"Order #{self.id} - {self.user.email} (₹{self.total_amount})"


class OrderItem(models.Model):
    """Stores each product purchased by a user inside an order."""
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="items")
    user = models.ForeignKey(app_user, on_delete=models.CASCADE, related_name="purchased_items")
    product = models.ForeignKey(new_products, on_delete=models.SET_NULL, null=True, blank=True)
    product_name = models.CharField(max_length=200)
    variant_label = models.CharField(max_length=50, blank=True, default="")
    product_price = models.DecimalField(max_digits=10, decimal_places=2)
    quantity = models.PositiveIntegerField(default=1)
    total_price = models.DecimalField(max_digits=10, decimal_places=2)
    purchased_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        indexes = [
            models.Index(fields=["order", "id"], name="myapp_orderitem_order_id_idx"),
            models.Index(fields=["user", "purchased_at"], name="myapp_orderitem_user_pur_idx"),
        ]

    def __str__(self):
        v = f" [{self.variant_label}]" if self.variant_label else ""
        return f"{self.user.email} - {self.product_name}{v} (x{self.quantity})"


class Review(models.Model):
    user = models.ForeignKey(app_user, on_delete=models.CASCADE, related_name="reviews")
    product = models.ForeignKey(new_products, on_delete=models.CASCADE, related_name="reviews")
    rating = models.PositiveSmallIntegerField(default=5)
    comment = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("user", "product")

    def __str__(self):
        return f"{self.product.products_name} - {self.rating}★ by {self.user.name}"


class WalletTransaction(models.Model):
    user = models.ForeignKey(app_user, on_delete=models.CASCADE, related_name="wallet_transactions")
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    tx_type = models.CharField(max_length=10, choices=(("CREDIT", "CREDIT"), ("DEBIT", "DEBIT")))
    description = models.CharField(max_length=255)
    order = models.ForeignKey(Order, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.user.email} | {self.tx_type} ₹{self.amount}"


class ContactMessage(models.Model):
    """Stores customer support / inquiry submissions from the Contact page."""
    name = models.CharField(max_length=120)
    email = models.EmailField()
    message = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.name} <{self.email}> ({self.created_at:%Y-%m-%d})"


class NewsletterSubscriber(models.Model):
    """Stores footer newsletter email signups."""
    email = models.EmailField(unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.email


class PowerBIEventLog(models.Model):
    """Audit trail of real-time order/cancellation events emitted for Power BI and Admin Live Monitor."""
    EVENT_CHOICES = (
        ("ORDER_PLACED", "Order Placed"),
        ("PAYMENT_PAID", "Payment Paid"),
        ("ORDER_DELIVERED", "Order Delivered"),
        ("ORDER_CANCELLED", "Order Cancelled"),
        ("MANUAL_SYNC", "Manual History Sync"),
    )
    DELIVERY_CHOICES = (
        ("LOCAL_ONLY", "Recorded Locally (No Push URL)"),
        ("QUEUED", "Queued for Power BI Push"),
        ("SENT", "Pushed to Power BI"),
        ("FAILED", "Power BI Push Failed"),
    )

    event_id = models.CharField(max_length=64, unique=True)
    order = models.ForeignKey(Order, on_delete=models.SET_NULL, null=True, blank=True, related_name="powerbi_events")
    order_ref_id = models.PositiveIntegerField(db_index=True)
    event_type = models.CharField(max_length=30, choices=EVENT_CHOICES, db_index=True)
    delivery_status = models.CharField(max_length=20, choices=DELIVERY_CHOICES, default="LOCAL_ONLY")
    http_status = models.PositiveSmallIntegerField(null=True, blank=True)
    error_message = models.CharField(max_length=255, blank=True, default="")
    payload_json = models.TextField(blank=True, default="{}")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"{self.event_type} | Order #{self.order_ref_id} ({self.delivery_status})"


class BotFAQ(models.Model):
    """Store-managed bilingual FAQs rendered on the Help/FAQ section and matched by Fruity."""

    CATEGORY_CHOICES = (
        ("product", "Products & Freshness"),
        ("order", "Order & Cart"),
        ("delivery", "Delivery & Pincode"),
        ("payment", "Payment & COD"),
        ("tracking", "Tracking & Cancel"),
        ("refund", "Refunds & Complaints"),
        ("guide", "Storage & Usage Guide"),
        ("offers", "Offers & Bulk Orders"),
        ("contact", "Store & Contact"),
    )

    question_gu = models.CharField(max_length=255)
    question_en = models.CharField(max_length=255, blank=True, default="")
    answer_gu = models.TextField()
    answer_en = models.TextField(blank=True, default="")
    category = models.CharField(max_length=30, choices=CATEGORY_CHOICES, default="product", db_index=True)
    keywords = models.CharField(max_length=300, blank=True, default="")
    hit_count = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True, db_index=True)
    sort_order = models.PositiveIntegerField(default=100)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["sort_order", "id"]
        verbose_name = "Fruity FAQ"
        verbose_name_plural = "Fruity FAQs"

    def __str__(self):
        return f"[{self.category}] {self.question_gu}"


class BotQuestionLog(models.Model):
    """Logs sanitized customer bot questions so unanswered or new questions can be promoted to FAQs."""

    user = models.ForeignKey(app_user, on_delete=models.SET_NULL, null=True, blank=True, related_name="bot_logs")
    session_ref = models.CharField(max_length=40, blank=True, default="")
    question_text = models.TextField()
    detected_lang = models.CharField(max_length=16, default="en")
    intent = models.CharField(max_length=50, default="general", db_index=True)
    reply_preview = models.TextField(blank=True, default="")
    needs_review = models.BooleanField(default=False, db_index=True)
    order_ref = models.CharField(max_length=30, blank=True, default="")
    complaint_photo = models.ImageField(upload_to="bot_complaints/", null=True, blank=True)
    helpful = models.BooleanField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "Fruity Question Log"
        verbose_name_plural = "Fruity Question Logs"

    def __str__(self):
        flag = " [REVIEW]" if self.needs_review else ""
        return f"({self.detected_lang}/{self.intent}){flag} {self.question_text[:60]}"


class Testimonial(models.Model):
    """Customer testimonials displayed in the Our Testimonials carousel and paginated directory."""

    AVATAR_PALETTE = (
        ("#198754", "#ffffff"),
        ("#0f5132", "#ffffff"),
        ("#157347", "#ffffff"),
        ("#2c6e49", "#ffffff"),
        ("#81c408", "#132a1c"),
        ("#ffb524", "#132a1c"),
        ("#0d6efd", "#ffffff"),
        ("#1f6f54", "#ffffff"),
    )

    customer_name = models.CharField(max_length=120)
    role_location = models.CharField(max_length=140, blank=True, default="Verified Customer, Ahmedabad")
    quote = models.TextField()
    rating = models.PositiveSmallIntegerField(default=5, db_index=True)
    product_tag = models.CharField(max_length=80, blank=True, default="Fresh Produce")
    avatar_img = models.CharField(max_length=120, blank=True, default="")
    sort_order = models.PositiveIntegerField(default=100, db_index=True)
    is_featured = models.BooleanField(default=True, db_index=True)
    is_active = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["sort_order", "id"]

    @property
    def initials(self):
        parts = [w[0].upper() for w in (self.customer_name or "FC").split() if w]
        return "".join(parts[:2]) or "FC"

    @property
    def avatar_style(self):
        idx = sum(ord(ch) for ch in (self.customer_name or "F")) % len(self.AVATAR_PALETTE)
        bg, fg = self.AVATAR_PALETTE[idx]
        return f"background:{bg};color:{fg};"

    def __str__(self):
        return f"{self.customer_name} ({self.rating}★) - {self.role_location}"


class SavedAddress(models.Model):
    """Per-user saved delivery addresses at checkout (strict max 4 per user)."""

    MAX_PER_USER = 4
    LABEL_CHOICES = (
        ("Home", "Home"),
        ("Office", "Office"),
        ("Other", "Other"),
    )

    user = models.ForeignKey(app_user, on_delete=models.CASCADE, related_name="saved_addresses")
    label = models.CharField(max_length=20, choices=LABEL_CHOICES, default="Home")
    first_name = models.CharField(max_length=100, blank=True, default="")
    last_name = models.CharField(max_length=100, blank=True, default="")
    company = models.CharField(max_length=200, blank=True, default="")
    address = models.TextField()
    city = models.CharField(max_length=100)
    zipcode = models.CharField(max_length=20)
    country = models.CharField(max_length=100, default="India")
    mobile = models.CharField(max_length=15, blank=True, default="")
    email = models.EmailField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at", "-id"]
        indexes = [
            models.Index(fields=["user", "-updated_at"], name="myapp_savedaddr_user_idx"),
        ]
        verbose_name = "Saved Address"
        verbose_name_plural = "Saved Addresses"

    def to_dict(self):
        return {
            "id": self.id,
            "label": self.label,
            "first_name": self.first_name or "",
            "last_name": self.last_name or "",
            "company": self.company or "",
            "address": self.address or "",
            "city": self.city or "",
            "zipcode": self.zipcode or "",
            "country": self.country or "India",
            "mobile": self.mobile or "",
            "email": self.email or "",
        }

    def __str__(self):
        return f"{self.user_id} [{self.label}] {self.address[:40]}, {self.city}"


