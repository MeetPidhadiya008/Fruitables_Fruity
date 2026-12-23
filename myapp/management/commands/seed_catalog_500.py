"""Management command to normalize base products and seed 500 distinct produce products with 1-to-1 unique photos."""

from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction

from myapp.catalog_500_data import FINAL_500_SPECS
from myapp.models import (
    BotFAQ,
    Category,
    Colour_fillter,
    ProductVariant,
    current_refill_cycle_date,
    new_products,
    size_fillter,
)


def _title_case_name(name):
    return " ".join(w[0].upper() + w[1:].lower() for w in (name or "").strip().split() if w)


EXISTING_UPDATES = {
    "aloe vera": ("aloe vera", "all_year", False, False, True, "Organic Pick", None),
    "apple": (
        "apple",
        "winter",
        True,
        True,
        True,
        "Best Seller",
        "Crisp, juicy, naturally sweet farm-fresh Kashmir apples handpicked at peak orchard crunch.",
    ),
    "dates": ("dates", "winter", True, True, False, "Winter Favorite", None),
    "strawberry": ("strawberry", "winter", True, True, True, "Trending Now", None),
    "cabbages": ("cabbages", "winter", False, True, False, "Daily Essential", None),
    "broccoli": ("broccoli", "winter", True, True, True, "Best Seller", None),
    "cauliflower": ("cauliflower", "winter", False, True, False, "Best Seller", None),
    "carrots": ("carrots", "winter", True, True, True, "Winter Favorite", None),
    "tamarind": ("tamarind", "all_year", False, False, False, "Kitchen Staple", None),
    "sweet lime": ("sweet lime", "monsoon", True, True, False, "Monsoon Immunity", None),
    "grapes": ("grapes", "summer", True, True, True, "Trending Now", None),
    "gooseberry": ("gooseberry", "winter", True, False, False, "Immunity Booster", None),
    "dragon fruit": ("dragon fruit", "monsoon", True, True, True, "Trending Now", None),
    "cantaloupe": ("cantaloupe", "summer", False, True, False, "Summer Cooler", None),
    "blueberry": ("blueberry", "winter", True, False, True, "Superfood Pick", None),
    "black plum": ("black plum", "monsoon", True, False, False, "Monsoon Special", None),
    "custard apple": ("custard apple", "winter", True, True, False, "Winter Favorite", None),
    "coconut": ("coconut", "all_year", False, True, False, "Daily Essential", None),
    "cherry": ("cherry", "summer", True, False, True, "Trending Now", None),
    "avocado": ("avocado", "monsoon", True, True, True, "Best Seller", None),
    "chiku": ("chiku", "winter", False, True, False, "High Demand", None),
    "mango": ("mango", "summer", True, True, True, "Summer King", None),
    "watermelon": ("watermelon", "summer", True, True, True, "Summer Cooler", None),
    "pomegranate": ("pomegranate", "winter", True, True, True, "Best Seller", None),
    "litchi": ("litchi", "summer", True, False, True, "Summer Favorite", None),
    "pears": ("pears", "monsoon", False, False, False, "Seasonal Crisp", None),
    "guava": ("guava", "winter", True, True, False, "Winter Favorite", None),
    "kiwi": ("kiwi", "monsoon", True, True, True, "Monsoon Immunity", None),
    "allspice": ("allspice", "all_year", False, False, False, "Aromatic Spice", None),
    "angelica": ("angelica", "all_year", False, False, False, "Herbal Choice", None),
    "anise": ("anise", "all_year", False, False, False, "Digestive Herb", None),
    "asafoetida": ("asafoetida", "all_year", False, True, False, "Kitchen Staple", None),
    "bay leaf": ("bay leaf", "all_year", False, True, False, "Daily Essential", None),
    "chicory": ("chicory", "all_year", False, False, False, "Wellness Brew", None),
    "chili pepper": ("chili pepper", "all_year", True, True, False, "High Demand", None),
    "figs": ("figs", "winter", True, True, True, "Best Seller", None),
    "horned melon": ("horned melon", "monsoon", True, False, False, "Exotic Trend", None),
    "jack fruit": ("jackfruit", "summer", False, True, False, "Summer Harvest", None),
    "jackfruit": ("jackfruit", "summer", False, True, False, "Summer Harvest", None),
    "blood orange": ("blood orange", "winter", True, False, True, "Winter Citrus", None),
    "star fruit": ("star fruit", "monsoon", False, False, False, "Monsoon Tangy", None),
    "dioscorea": ("dioscorea", "winter", False, False, False, "Winter Undhiyu", None),
    "cassava": ("cassava", "all_year", False, False, False, "Root Energy", None),
    "beets": ("beets", "winter", True, True, False, "Best Seller", None),
    "ladiesfinger": (
        "ladyfinger",
        "monsoon",
        True,
        True,
        False,
        "High Demand",
        "Tender, crisp, farm-fresh green ladyfinger (bhindi) ideal for daily stir-fries and sambar.",
    ),
    "ladyfinger": (
        "ladyfinger",
        "monsoon",
        True,
        True,
        False,
        "High Demand",
        "Tender, crisp, farm-fresh green ladyfinger (bhindi) ideal for daily stir-fries and sambar.",
    ),
}


def _season_label_from_tag(tag):
    return {
        "winter": "Winter (November - March)",
        "summer": "Summer (March - June)",
        "monsoon": "Monsoon (July - October)",
        "all_year": "All Year Round",
    }.get(tag, "All Year Round")


class Command(BaseCommand):
    help = "Normalize base products and replace/seed 500 distinct produce items with 1-to-1 unique web photos."

    def add_arguments(self, parser):
        parser.add_argument(
            "--target-new",
            type=int,
            default=500,
            help="Exact count of distinct curated catalog products to keep on top of base products (default: 500).",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        target_new = min(len(FINAL_500_SPECS), max(1, int(options["target_new"])))
        media_dir = Path(settings.MEDIA_ROOT) / "new_products"
        fallback_media_dir = Path(settings.BASE_DIR) / "media" / "new_products"
        media_dir.mkdir(parents=True, exist_ok=True)

        # Clean up tiny (<500 byte) orphaned dummy GIF files from unisolated test runs
        cleaned_dummies = 0
        referenced = set(new_products.objects.values_list("products_image", flat=True))
        for fpath in list(media_dir.iterdir()):
            if fpath.is_file() and fpath.stat().st_size < 500 and f"new_products/{fpath.name}" not in referenced:
                try:
                    fpath.unlink()
                    cleaned_dummies += 1
                except OSError:
                    pass

        for faq in BotFAQ.objects.all():
            changed = False
            if "NetBanking" in (faq.answer_gu or ""):
                faq.answer_gu = faq.answer_gu.replace("NetBanking", "Net Banking")
                changed = True
            if "NetBanking" in (faq.answer_en or ""):
                faq.answer_en = faq.answer_en.replace("NetBanking", "Net Banking")
                changed = True
            if changed:
                faq.save(update_fields=["answer_gu", "answer_en"])

        categories = {c.name: c for c in Category.objects.all()}
        for required_cat in (
            "Fruits", "Juicy Fruits", "Exotic Fruits",
            "Vegetables", "Leafy Vegetables", "Root Vegetables",
            "Organic Products", "Fresh Products", "Herbs",
        ):
            if required_cat not in categories:
                categories[required_cat] = Category.objects.create(name=required_cat)

        colours = {c.colour_name: c for c in Colour_fillter.objects.all()}
        for col in ("Red", "Yellow", "Green", "Black", "Orange", "Blue", "Brown", "White"):
            if col not in colours:
                colours[col] = Colour_fillter.objects.create(colour_name=col)

        sizes = {s.size_name: s for s in size_fillter.objects.all()}
        for sz in ("Big", "Medium", "Small"):
            if sz not in sizes:
                sizes[sz] = size_fillter.objects.create(size_name=sz)

        cycle_date = current_refill_cycle_date()

        # 1. Normalize base 44 products (id <= 59) to Title Case
        base_qs = list(new_products.objects.filter(id__lte=59).order_by("id"))
        updated_base = 0
        for p in base_qs:
            raw_lower = (p.products_name or "").strip().lower()
            if raw_lower in EXISTING_UPDATES:
                nm, s_tag, tr, bs, feat, s_label, desc_override = EXISTING_UPDATES[raw_lower]
                p.products_name = _title_case_name(nm)
                p.season_tag = s_tag
                p.season = _season_label_from_tag(s_tag)
                p.is_trending = tr
                p.is_bestseller = bs
                p.is_featured = feat
                p.sales_tag = s_label
                if desc_override:
                    p.products_discription = desc_override
            else:
                p.products_name = _title_case_name(p.products_name)
            if p.products_discription and "Freshens" in p.products_discription:
                p.products_discription = p.products_discription.replace("Freshens", "Freshen")
            p.save()
            updated_base += 1

        # 2. Replace/update the 500 non-base products (id > 59) in place cleanly so no duplicates remain
        existing_nonbase = list(new_products.objects.filter(id__gt=59).order_by("id"))
        specs = FINAL_500_SPECS[:target_new]

        to_update = []
        to_create = []
        for idx, spec in enumerate(specs):
            name, cat_name, price, col_name, sz_name, wt, s_tag, trending, bestseller, featured, sales_tag, img_file, desc = spec
            name = _title_case_name(name)
            if not (media_dir / img_file).exists() and not (fallback_media_dir / img_file).exists():
                raise RuntimeError(f"Unique photo missing on disk: {img_file}")

            fields = dict(
                products_name=name,
                products_price=Decimal(str(price)).quantize(Decimal("0.01")),
                products_image=f"new_products/{img_file}",
                products_discription=desc,
                category=categories[cat_name],
                Colour_fillter=colours[col_name],
                size_fillter=sizes[sz_name],
                pack_weight=wt,
                season=_season_label_from_tag(s_tag),
                season_tag=s_tag,
                is_trending=trending,
                is_bestseller=bestseller,
                is_featured=featured,
                sales_tag=sales_tag,
                harvest_info=f"Farm-fresh {name.lower()} harvested carefully for peak flavor and nutrition.",
                health_benefits="Rich in natural vitamins, antioxidants, and fiber for wholesome daily nourishment.",
                storage_tip="Keep cool and dry or refrigerate in a breathable produce bag for maximum freshness.",
                stock_qty=500,
                max_stock=500,
                last_refill_date=cycle_date,
            )
            if idx < len(existing_nonbase):
                obj = existing_nonbase[idx]
                for k, v in fields.items():
                    setattr(obj, k, v)
                to_update.append(obj)
            else:
                to_create.append(new_products(**fields))

        if to_update:
            update_fields = list(fields.keys())
            new_products.objects.bulk_update(to_update, update_fields, batch_size=250)
        if to_create:
            new_products.objects.bulk_create(to_create, batch_size=250)

        # If more than target_new non-base items existed previously, trim extras
        if len(existing_nonbase) > len(specs):
            extra_ids = [o.id for o in existing_nonbase[len(specs):]]
            new_products.objects.filter(id__in=extra_ids).delete()

        # Sync variants cleanly for all non-base products
        nonbase_ids = [o.id for o in new_products.objects.filter(id__gt=59)]
        ProductVariant.objects.filter(product_id__in=nonbase_ids).delete()
        variants_to_create = []
        for prod in new_products.objects.filter(id__in=nonbase_ids).order_by("id"):
            base_pr = Decimal(str(prod.products_price))
            p250 = max(Decimal("10"), (base_pr * Decimal("0.30")).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
            p500 = max(Decimal("18"), (base_pr * Decimal("0.55")).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
            variants_to_create.extend([
                ProductVariant(product=prod, label="250g", price=p250, is_default=False),
                ProductVariant(product=prod, label="500g", price=p500, is_default=False),
                ProductVariant(product=prod, label="1kg", price=base_pr.quantize(Decimal("0.01")), is_default=True),
            ])
        if variants_to_create:
            ProductVariant.objects.bulk_create(variants_to_create, batch_size=1000)

        self.stdout.write(
            self.style.SUCCESS(
                f"Normalized {updated_base} base product(s), updated {len(to_update)} & created {len(to_create)} unique product(s), "
                f"cleaned {cleaned_dummies} dummy file(s) -> Total catalog = {new_products.objects.count()}."
            )
        )
