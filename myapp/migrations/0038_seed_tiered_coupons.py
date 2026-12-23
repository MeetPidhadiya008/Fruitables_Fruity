from django.db import migrations


TIERED_COUPONS = [
    {
        "name": f"FRUIT{tier // 10}",
        "min_cart_value": tier,
        "price_off": tier // 10,
        "description": f"Flat ₹{tier // 10} OFF on orders above ₹{tier} (1 use per user)",
    }
    for tier in range(500, 5500, 500)
]


def seed_tiered_coupons(apps, schema_editor):
    Coupon = apps.get_model("myapp", "Coupon")
    for item in TIERED_COUPONS:
        Coupon.objects.get_or_create(
            name=item["name"],
            defaults={
                "user": None,
                "description": item["description"],
                "min_cart_value": item["min_cart_value"],
                "price_off": item["price_off"],
                "active": True,
                "expiry_date": None,
                "max_uses_per_user": 1,
            },
        )


def unseed_tiered_coupons(apps, schema_editor):
    Coupon = apps.get_model("myapp", "Coupon")
    names = [item["name"] for item in TIERED_COUPONS]
    Coupon.objects.filter(name__in=names, user__isnull=True).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("myapp", "0037_seed_bot_faqs"),
    ]

    operations = [
        migrations.RunPython(seed_tiered_coupons, reverse_code=unseed_tiered_coupons),
    ]
