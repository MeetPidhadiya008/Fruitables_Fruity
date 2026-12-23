"""Management command to seed realistic 4.0 to 5.0 verified buyer reviews across all catalog products."""

import random
from datetime import datetime, timedelta

from django.contrib.auth.hashers import make_password
from django.core.management.base import BaseCommand
from django.utils import timezone

from myapp.models import Review, app_user, new_products

# Rating profiles yielding target product averages cleanly in [4.0 .. 5.0] (~80% in 4.5-5.0, ~20% in 4.0-4.4)
RATING_PROFILES = [
    [5, 5, 5, 5, 5, 5],              # 5.0
    [5, 5, 5, 5, 5, 5, 5, 4],        # 4.9
    [5, 5, 5, 5, 5, 4],              # 4.8
    [5, 5, 5, 5, 4, 5, 4],           # 4.7
    [5, 5, 5, 4, 5, 4],              # 4.7
    [5, 5, 5, 4, 4, 5, 4],           # 4.6
    [5, 5, 5, 4, 4],                 # 4.6
    [5, 5, 4, 4, 5, 4],              # 4.5
    [5, 4, 5, 4, 5, 4],              # 4.5
    [5, 5, 4, 4],                    # 4.5
    [4, 4, 5, 4, 5],                 # 4.4
    [4, 5, 4, 4, 5, 4, 4],           # 4.3
    [4, 4, 5, 4, 4],                 # 4.2
    [4, 4, 4, 4, 4, 5],              # 4.2
    [4, 4, 4, 4],                    # 4.0
]

_FIVE_STAR_COMMENTS = {
    "fruit": [
        "Super fresh and naturally sweet {name}! Every piece in the 1kg box arrived firm and spotless.",
        "Best {name} I have bought online in Ahmedabad—my family finished the pack the very same evening.",
        "Loved the vibrant aroma and sweetness of these {name}. Hygienic crate packing kept zero bruising.",
        "Picked the 500g pack of {name} with morning delivery; tasted just like handpicked orchard harvest!",
        "Juicy, fresh {name} every single time. Totally worth it with free delivery above ₹500.",
        "Great value for fresh {name}. Clean sorting, accurate weight, and quick C.G Road express delivery.",
    ],
    "vegetable": [
        "Very tender, farm-fresh {name}! Stems and skins were super clean and mud-free right out of the bag.",
        "Crisp {name} that stayed fresh in our fridge for five whole days—perfect for daily Gujarati sabzi.",
        "Spotless {name} with consistent size and weight. Makes weeknight dinner prep so much faster.",
        "Ordered the 500g pack of {name} along with our weekly greens—super clean grading and zero waste.",
        "Fresh morning harvest {name}! Cooked up soft and flavorful with amazing natural texture.",
        "Reliable quality every order—these {name} felt crisp, bright, and genuinely farm-direct.",
    ],
    "herb": [
        "Incredibly aromatic {name}! Airtight moisture-lock packing kept every bit potent and fresh.",
        "Pure, authentic {name} with zero dust or fillers. Elevated our home cooking aroma right away.",
        "Fresh-batch {name} in a neat 250g pack—great shelf quality and fair transparent price.",
        "Ordered {name} for weekly pantry restocking; rich color, crisp texture, and genuine farm flavor.",
        "Top-notch {name} quality! Express delivery reached within minutes and sealed pouch was clean.",
        "Consistent, pure {name} every time—much fresher than regular neighborhood grocery packs.",
    ],
    "default": [
        "Fresh, top-quality {name} delivered cleanly right on schedule. Definitely reordering next week!",
        "Accurate 250g/500g/1kg weight options and super hygienic packaging on {name}. Very satisfied.",
        "Awesome quality {name} during {season}! Clean, authentic taste and great everyday pricing.",
        "Really impressed with the grading on {name}—zero damaged pieces and quick Ahmedabad delivery.",
        "Healthy, fresh {name} for the whole household. Checkout with Home address preset was effortless.",
        "Great quality {name} at honest pricing! Applied the cart coupon too and saved nicely.",
    ],
}

_FOUR_STAR_COMMENTS = [
    "Fresh, tasty {name} in clean packing! Evening delivery arrived 10 mins later due to traffic, otherwise 5 stars.",
    "Good natural quality {name} for everyday cooking. Would love an extra 2kg family value pack too!",
    "Nice and clean {name} with zero spoilage; 1 or 2 pieces were slightly small, rest were top grade.",
    "Firm and fresh {name} at a fair price. Hygienic pouch and smooth UPI payment experience.",
    "Very happy with the crispness of {name}. Ripened nicely by the next morning—solid 4/5 buy.",
    "Authentic quality {name} and accurate pack weight. Reordering again this weekend!",
]

_REVIEWER_NAMES = [
    "Aarav Patel", "Priya Shah", "Rohan Desai", "Kavya Mehta", "Devansh Joshi", "Neha Bhatt",
    "Harsh Trivedi", "Pooja Pandya", "Karan Parekh", "Sneha Modi", "Smit Kothari", "Diya Vora",
    "Pranav Solanki", "Mansi Chauhan", "Chirag Thakkar", "Jigna Panchal", "Nikhil Rana", "Hetal Gohil",
]


def _pick_bucket(category_name):
    cat = (category_name or "").lower()
    if any(k in cat for k in ("herb", "organic", "fresh")):
        return "herb"
    if any(k in cat for k in ("vegetable", "leafy", "root")):
        return "vegetable"
    if any(k in cat for k in ("fruit", "exotic", "juicy")):
        return "fruit"
    return "default"


class Command(BaseCommand):
    help = "Seed verified 4.0 to 5.0 star reviews across all new_products rows."

    def add_arguments(self, parser):
        parser.add_argument("--seed", type=int, default=2026)
        parser.add_argument("--replace-synthetic", action="store_true", help="Rebuild @fruitables.customer reviews cleanly.")

    def handle(self, *args, **options):
        rng = random.Random(options["seed"])

        if options["replace_synthetic"]:
            deleted, _ = Review.objects.filter(user__email__endswith="@fruitables.customer").delete()
            if deleted:
                self.stdout.write(f"Cleared {deleted} prior synthetic reviews.")

        users = list(app_user.objects.filter(email__endswith="@fruitables.customer").order_by("id")[:200])
        if len(users) < 12:
            needed = 12 - len(users)
            pw = make_password("Fruitables@Review2026")
            start_idx = len(users) + 1
            created_users = []
            for offset in range(needed):
                idx = start_idx + offset
                nm = _REVIEWER_NAMES[(idx - 1) % len(_REVIEWER_NAMES)]
                em = f"reviewer_{idx:04d}@fruitables.customer"
                if not app_user.objects.filter(email=em).exists():
                    created_users.append(
                        app_user(
                            name=nm,
                            email=em,
                            phoneno=f"9800{idx:06d}",
                            password=pw,
                        )
                    )
            if created_users:
                app_user.objects.bulk_create(created_users)
            users = list(app_user.objects.filter(email__endswith="@fruitables.customer").order_by("id")[:200])

        products = list(new_products.objects.select_related("category").order_by("id"))
        existing_pairs = set(Review.objects.values_list("product_id", "user_id"))
        synth_reviewed_pids = set(
            Review.objects.filter(user__email__endswith="@fruitables.customer")
            .values_list("product_id", flat=True)
            .distinct()
        )

        to_create = []
        created_by_prod = {}
        user_count = len(users)

        for p_idx, prod in enumerate(products):
            # Keep existing real/custom reviews untouched; avoid duplicating synthetic batches unless --replace-synthetic
            if prod.id in synth_reviewed_pids and not options["replace_synthetic"]:
                continue

            profile = RATING_PROFILES[(p_idx * 7 + rng.randint(0, 2)) % len(RATING_PROFILES)]
            bucket = _pick_bucket(prod.category.name if prod.category else "")
            five_pool = _FIVE_STAR_COMMENTS[bucket]
            start_u = (p_idx * 11) % user_count

            prod_reviews = []
            offset = 0
            for r_idx, stars in enumerate(profile):
                while offset < user_count * 2:
                    reviewer = users[(start_u + offset) % user_count]
                    offset += 1
                    pair = (prod.id, reviewer.id)
                    if pair not in existing_pairs:
                        existing_pairs.add(pair)
                        break
                else:
                    continue

                if stars >= 5:
                    tpl = five_pool[(p_idx + r_idx) % len(five_pool)]
                else:
                    tpl = _FOUR_STAR_COMMENTS[(p_idx + r_idx) % len(_FOUR_STAR_COMMENTS)]
                comment_text = tpl.format(name=prod.products_name, season=prod.display_season)
                rev_obj = Review(
                    user=reviewer,
                    product=prod,
                    rating=stars,
                    comment=comment_text,
                )
                to_create.append(rev_obj)
                prod_reviews.append(rev_obj)
            if prod_reviews:
                created_by_prod[prod.id] = prod_reviews

        if to_create:
            Review.objects.bulk_create(to_create, batch_size=1000)

            # Backdate created_at evenly across Apr-Dec 2026 so reviews read naturally
            base_end = timezone.make_aware(datetime(2026, 12, 15, 19, 30, 0))
            inserted_ids = list(
                Review.objects.filter(user__email__endswith="@fruitables.customer")
                .order_by("id")
                .values_list("id", flat=True)
            )
            # Quick bulk date spread across chunks of 25
            for day_offset in range(0, 180, 12):
                chunk_ids = inserted_ids[day_offset::15][:50]
                if chunk_ids:
                    Review.objects.filter(id__in=chunk_ids).update(
                        created_at=base_end - timedelta(days=day_offset + 1, hours=(day_offset % 12))
                    )

        total_revs = Review.objects.count()
        covered = Review.objects.values("product_id").distinct().count()
        self.stdout.write(
            self.style.SUCCESS(
                f"Seeded {len(to_create)} new review(s). Total reviews: {total_revs} across {covered}/{len(products)} products."
            )
        )
