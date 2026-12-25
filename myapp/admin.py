from django.contrib import admin
from .models import (
    app_user,
    Category,
    new_products,
    ProductVariant,
    Colour_fillter,
    size_fillter,
    Cart,
    CartItem,
    Wishlist,
    Coupon,
    Order,
    OrderItem,
    Review,
    WalletTransaction,
    ContactMessage,
    NewsletterSubscriber,
    PowerBIEventLog,
    BotFAQ,
    BotQuestionLog,
    SavedAddress,
    Testimonial,
)


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    readonly_fields = ("product", "product_name", "variant_label", "product_price", "quantity", "total_price", "purchased_at")


class CartItemInline(admin.TabularInline):
    model = CartItem
    extra = 0


class ProductVariantInline(admin.TabularInline):
    model = ProductVariant
    extra = 1


@admin.register(app_user)
class AppUserAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "email", "phoneno", "wallet_balance", "orders_placed", "liked_items", "cart_items")
    search_fields = ("name", "email", "phoneno")

    @admin.display(description="Total Orders")
    def orders_placed(self, obj):
        return obj.total_orders_count()

    @admin.display(description="Wishlist Items")
    def liked_items(self, obj):
        return obj.wishlist_count()

    @admin.display(description="Cart Items")
    def cart_items(self, obj):
        return obj.cart_items_count()


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = (
        "id", "user", "first_name", "total_amount", "delivery_type",
        "order_status", "payment_method", "payment_status", "refund_status", "created_at"
    )
    list_editable = ("order_status", "payment_status")
    list_filter = ("order_status", "delivery_type", "payment_method", "payment_status", "refund_status", "created_at")
    search_fields = ("user__email", "email", "first_name", "mobile")
    inlines = [OrderItemInline]


@admin.register(OrderItem)
class OrderItemAdmin(admin.ModelAdmin):
    list_display = ("id", "order", "user", "product_name", "variant_label", "product_price", "quantity", "total_price", "purchased_at")
    list_filter = ("purchased_at", "user")
    search_fields = ("user__email", "product_name")


@admin.register(Cart)
class CartAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "created_at")
    search_fields = ("user__email",)
    inlines = [CartItemInline]


@admin.register(CartItem)
class CartItemAdmin(admin.ModelAdmin):
    list_display = ("id", "cart", "product", "variant_label", "unit_price", "quantity", "added_at")
    list_filter = ("cart__user",)


@admin.register(Wishlist)
class WishlistAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "product", "added_at")
    list_filter = ("user",)
    search_fields = ("user__email", "product__products_name")


@admin.register(new_products)
class NewProductsAdmin(admin.ModelAdmin):
    list_display = (
        "id", "products_name", "category", "products_price", "stock_qty",
        "season_tag", "is_trending", "is_bestseller", "is_featured", "sales_tag", "date"
    )
    list_editable = ("products_price", "stock_qty", "is_trending", "is_bestseller", "is_featured")
    list_filter = ("category", "season_tag", "is_trending", "is_bestseller", "is_featured", "season")
    search_fields = ("products_name", "products_discription", "season", "sales_tag")
    inlines = [ProductVariantInline]


@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    list_display = ("id", "product", "user", "rating", "created_at")
    list_filter = ("rating", "created_at")
    search_fields = ("product__products_name", "user__email", "comment")


@admin.register(WalletTransaction)
class WalletTransactionAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "tx_type", "amount", "description", "order", "created_at")
    list_filter = ("tx_type", "created_at")
    search_fields = ("user__email", "description")


admin.site.register(Category)
admin.site.register(Colour_fillter)
admin.site.register(size_fillter)
admin.site.register(Coupon)
admin.site.register(ProductVariant)


@admin.register(ContactMessage)
class ContactMessageAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "email", "created_at")
    search_fields = ("name", "email", "message")
    readonly_fields = ("name", "email", "message", "created_at")


@admin.register(NewsletterSubscriber)
class NewsletterSubscriberAdmin(admin.ModelAdmin):
    list_display = ("id", "email", "created_at")
    search_fields = ("email",)
    readonly_fields = ("created_at",)


@admin.register(PowerBIEventLog)
class PowerBIEventLogAdmin(admin.ModelAdmin):
    list_display = ("id", "event_type", "order_ref_id", "delivery_status", "http_status", "created_at")
    list_filter = ("event_type", "delivery_status", "created_at")
    search_fields = ("order_ref_id", "event_id", "error_message")
    readonly_fields = ("event_id", "order", "order_ref_id", "event_type", "delivery_status", "http_status", "error_message", "payload_json", "created_at")


@admin.register(BotFAQ)
class BotFAQAdmin(admin.ModelAdmin):
    list_display = ("id", "category", "question_gu", "question_en", "hit_count", "is_active", "sort_order")
    list_editable = ("is_active", "sort_order")
    list_filter = ("category", "is_active")
    search_fields = ("question_gu", "question_en", "answer_gu", "answer_en", "keywords")


@admin.action(description="Promote selected questions into Fruity FAQ drafts")
def promote_logs_to_faq(modeladmin, request, queryset):
    created_count = 0
    for log in queryset:
        q = (log.question_text or "").strip()[:250]
        if not q or BotFAQ.objects.filter(question_gu__iexact=q).exists():
            continue
        BotFAQ.objects.create(
            question_gu=q,
            question_en=q,
            answer_gu=log.reply_preview or "Customer care (+91 6355971775) par sampark karo.",
            answer_en=log.reply_preview or "Please contact support at +91 6355971775.",
            category="product",
            keywords="",
            is_active=False,
        )
        log.needs_review = False
        log.save(update_fields=["needs_review"])
        created_count += 1
    modeladmin.message_user(request, f"Created {created_count} draft FAQ entry(s) for review.")


@admin.register(BotQuestionLog)
class BotQuestionLogAdmin(admin.ModelAdmin):
    list_display = ("id", "detected_lang", "intent", "needs_review", "helpful", "order_ref", "short_question", "created_at")
    list_filter = ("needs_review", "intent", "detected_lang", "helpful", "created_at")
    search_fields = ("question_text", "reply_preview", "order_ref", "user__email")
    readonly_fields = ("user", "session_ref", "question_text", "detected_lang", "intent", "reply_preview", "order_ref", "complaint_photo", "helpful", "created_at")
    actions = [promote_logs_to_faq]

    @admin.display(description="Question")
    def short_question(self, obj):
        return (obj.question_text or "")[:80]


@admin.register(Testimonial)
class TestimonialAdmin(admin.ModelAdmin):
    list_display = ("sort_order", "customer_name", "role_location", "rating", "product_tag", "is_featured", "is_active")
    list_filter = ("rating", "is_featured", "is_active")
    search_fields = ("customer_name", "role_location", "quote", "product_tag")
    list_editable = ("is_featured", "is_active")


@admin.register(SavedAddress)
class SavedAddressAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "label", "city", "zipcode", "country", "updated_at")
    list_filter = ("label", "country")
    search_fields = ("user__email", "address", "city", "zipcode", "mobile")


