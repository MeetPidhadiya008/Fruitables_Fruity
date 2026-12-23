"""Management command to generate 50,000 realistic orders from 1 Jan 2026 to 15 Dec 2026."""

from datetime import date, datetime, timedelta
from decimal import Decimal
import random
import time
from zoneinfo import ZoneInfo

from django.contrib.auth.hashers import make_password
from django.core.management.base import BaseCommand
from django.db import connection, transaction

from myapp.models import Coupon, Order, OrderItem, ProductVariant, app_user, new_products

IST = ZoneInfo("Asia/Kolkata")

FIRST_NAMES = [
    "Aarav", "Vivaan", "Aditya", "Vihaan", "Arjun", "Sai", "Reyansh", "Ayaan", "Krishna", "Ishaan",
    "Shaurya", "Atharva", "Dhruv", "Kabir", "Ritvik", "Ananya", "Diya", "Myra", "Aadhya", "Anvi",
    "Pari", "Prisha", "Riya", "Saanvi", "Ira", "Kavya", "Kiara", "Nitya", "Avni", "Meera",
    "Meet", "Karan", "Rohan", "Dev", "Harsh", "Yash", "Nikhil", "Pranav", "Siddharth", "Manav",
    "Priya", "Neha", "Pooja", "Sneha", "Komal", "Khushi", "Nidhi", "Shruti", "Tanvi", "Jhanvi",
    "Bhavik", "Chirag", "Darshan", "Fenil", "Gaurav", "Hardik", "Jigar", "Keyur", "Mayur", "Nilesh",
    "Parth", "Raj", "Sagar", "Tushar", "Uday", "Varun", "Kunal", "ankit", "Vikas", "Hiren",
    "Dharti", "Bhoomi", "Hetvi", "Krupali", "Mansi", "Nirali", "Payal", "Roshni", "Sonal", "Urvi",
]

LAST_NAMES = [
    "Patel", "Shah", "Mehta", "Desai", "Joshi", "Modi", "Parikh", "Pandya", "Trivedi", "Bhatt",
    "Vyas", "Dave", "Raval", "Thakkar", "Panchal", "Prajapati", "Solanki", "Parmar", "Chauhan", "Rathod",
    "Pidhadiya", "Gajera", "Sorathiya", "Vaghasiya", "Kothari", "Sanghvi", "Sheth", "Zaveri", "Kapadia", "Choksi",
    "Sharma", "Verma", "Gupta", "Agarwal", "Singhal", "Bansal", "Mittal", "Malhotra", "Kapoor", "Khanna",
    "Nair", "Menon", "Iyer", "Rao", "Reddy", "Kulkarni", "Jadhav", "More", "Kadam", "Gokhale",
]

AHMEDABAD_LOCATIONS = [
    ("Samudra Complex, C.G Road, Navrangpura", "Navrangpura", "380009"),
    ("Green Valley Residency, Satellite Road", "Satellite", "380015"),
    ("Pinnacle Business Park, Prahlad Nagar", "Prahlad Nagar", "380015"),
    ("Titanium City Centre, Anand Nagar Road", "Anand Nagar", "380015"),
    ("Shivalik Avenue, Bodakdev, S.G Highway", "Bodakdev", "380054"),
    ("Safal Parisar, South Bopal", "Bopal", "380058"),
    ("Aarohi Elysium, Ambli Bopal Road", "Ambli", "380058"),
    ("Gota Cross Road, Vandematram Arcade", "Gota", "382481"),
    ("Kankaria Lake Front, Maninagar", "Maninagar", "380008"),
    ("Sindhu Bhavan Road, Thaltej", "Thaltej", "380059"),
    ("Himalaya Mall Road, Drive In, Memnagar", "Memnagar", "380052"),
    ("IIM Road, Panjrapole, Ambawadi", "Ambawadi", "380015"),
    ("Paldi Cross Road, Near Tagore Hall", "Paldi", "380007"),
    ("Science City Road, Sola", "Sola", "380060"),
    ("132 Feet Ring Road, Naranpura", "Naranpura", "380013"),
    ("Swaminarayan Mandir Road, Shahibaug", "Shahibaug", "380004"),
    ("Ankur Char Rasta, Nava Vadaj", "Nava Vadaj", "380013"),
    ("Nikol Gam Road, Near D-Mart", "Nikol", "382350"),
    ("Tapovan Circle, Chandkheda", "Chandkheda", "382424"),
    ("Law Garden Circle, Ellisbridge", "Ellisbridge", "380006"),
    ("Vastrapur Lake Lane, Vastrapur", "Vastrapur", "380015"),
    ("Naroda Patiya, NH-8", "Naroda", "382330"),
]

COMPANIES = [
    "", "", "", "Code Vibe Innovation", "Shreeji Residency", "Satyam Towers",
    "Sunview Heights", "Riverfront Enclave", "Gokul Apartment", "Orchid Whitefield",
]

DELIVERY_PARTNERS = [
    ("Arjun Parmar", "+91 98250 11223"),
    ("Rohan Solanki", "+91 98250 33445"),
    ("Mahesh Chauhan", "+91 98250 55667"),
    ("Vikram Rathod", "+91 98250 77889"),
    ("Kishan Thakor", "+91 98250 99001"),
]

CANCEL_REASONS = [
    "Changed delivery schedule plan",
    "Ordered wrong pack weight by mistake",
    "Placed duplicate order accidentally",
    "Need to change delivery address area",
    "Purchased locally due to urgency",
]

SCHEDULED_SLOTS = [
    "Morning (7 AM - 10 AM)",
    "Afternoon (12 PM - 3 PM)",
    "Evening (5 PM - 8 PM)",
]

PAYMENT_METHODS = [
    "Online (UPI)",
    "COD",
    "Card",
    "Net Banking",
    "Pay Later",
]
PAYMENT_WEIGHTS = [38, 26, 16, 11, 9]


def _season_bucket(month):
    if month in (11, 12, 1, 2):
        return "winter"
    if month in (3, 4, 5, 6):
        return "summer"
    return "monsoon"


class Command(BaseCommand):
    help = "Generate 50,000 realistic synthetic orders (Jan 1, 2026 - Dec 15, 2026) with diverse/repeat customers, all payment modes, and 100% product coverage."

    def add_arguments(self, parser):
        parser.add_argument("--count", type=int, default=50000, help="Number of orders to create (default: 50000).")
        parser.add_argument("--customers", type=int, default=9000, help="Number of distinct fake customers to seed (default: 9000).")
        parser.add_argument("--seed", type=int, default=2026, help="Random seed for reproducibility.")
        parser.add_argument("--replace", action="store_true", help="Delete previously seeded @fruitables.customer data before inserting.")

    def handle(self, *args, **options):
        t0 = time.time()
        rng = random.Random(int(options["seed"]))
        target_orders = max(100, int(options["count"]))
        target_customers = max(50, int(options["customers"]))

        if options["replace"]:
            self.stdout.write("Removing previously seeded synthetic 2026 orders/customers...")
            with transaction.atomic():
                with connection.cursor() as cur:
                    order_sub = "SELECT id FROM myapp_order WHERE email LIKE %s"
                    user_sub = "SELECT id FROM myapp_app_user WHERE email LIKE %s"
                    pat = "%@fruitables.customer"
                    cur.execute(f"DELETE FROM myapp_powerbieventlog WHERE order_id IN ({order_sub})", [pat])
                    cur.execute(f"DELETE FROM myapp_wallettransaction WHERE order_id IN ({order_sub})", [pat])
                    cur.execute(f"DELETE FROM myapp_orderitem WHERE order_id IN ({order_sub})", [pat])
                    cur.execute("DELETE FROM myapp_order WHERE email LIKE %s", [pat])
                    cur.execute(f"DELETE FROM myapp_cartitem WHERE cart_id IN (SELECT id FROM myapp_cart WHERE user_id IN ({user_sub}))", [pat])
                    cur.execute(f"DELETE FROM myapp_cart WHERE user_id IN ({user_sub})", [pat])
                    cur.execute(f"DELETE FROM myapp_wishlist WHERE user_id IN ({user_sub})", [pat])
                    cur.execute(f"DELETE FROM myapp_coupon WHERE user_id IN ({user_sub})", [pat])
                    cur.execute(f"DELETE FROM myapp_review WHERE user_id IN ({user_sub})", [pat])
                    cur.execute(f"DELETE FROM myapp_botquestionlog WHERE user_id IN ({user_sub})", [pat])
                    cur.execute(f"DELETE FROM myapp_wallettransaction WHERE user_id IN ({user_sub})", [pat])
                    cur.execute(f"DELETE FROM myapp_orderitem WHERE user_id IN ({user_sub})", [pat])
                    cur.execute("DELETE FROM myapp_app_user WHERE email LIKE %s", [pat])
        else:
            existing_fake_orders = Order.objects.filter(email__endswith="@fruitables.customer").count()
            if existing_fake_orders >= target_orders:
                self.stdout.write(self.style.WARNING(f"Already {existing_fake_orders} synthetic orders present. Pass --replace to regenerate."))
                return

        all_products = list(new_products.objects.select_related("category").prefetch_related("variants").order_by("id"))
        if not all_products:
            raise RuntimeError("No products found in catalog. Run seed_catalog_500 first.")

        # Precompute variant options per product
        prod_variants = {}
        under_500_products = []
        for p in all_products:
            vars_db = list(p.variants.all())
            if vars_db:
                v_list = [(v.label, Decimal(str(v.price))) for v in vars_db]
            else:
                v_list = [("1kg", Decimal(str(p.products_price)))]
            prod_variants[p.id] = v_list
            if min(pr for _, pr in v_list) <= Decimal("250"):
                under_500_products.append(p)
        if not under_500_products:
            under_500_products = sorted(all_products, key=lambda x: x.products_price)[:50]

        # Build customer pool
        existing_emails = set(e.lower() for e in app_user.objects.values_list("email", flat=True) if e)
        existing_phones = set(app_user.objects.values_list("phoneno", flat=True) if True else [])
        shared_pw = make_password("Customer@2026")

        existing_custs = list(app_user.objects.filter(email__endswith="@fruitables.customer"))
        customers_needed = max(0, target_customers - len(existing_custs))
        new_users = []
        phone_seq = 9100000001
        cust_seq = 1
        while len(new_users) < customers_needed:
            fn = rng.choice(FIRST_NAMES).capitalize()
            ln = rng.choice(LAST_NAMES)
            email = f"{fn.lower()}.{ln.lower()}.{cust_seq}@fruitables.customer"
            cust_seq += 1
            if email in existing_emails:
                continue
            while str(phone_seq) in existing_phones:
                phone_seq += 1
            phone_str = str(phone_seq)
            phone_seq += 1
            existing_emails.add(email)
            existing_phones.add(phone_str)
            new_users.append(
                app_user(
                    name=f"{fn} {ln}",
                    email=email,
                    phoneno=phone_str,
                    password=shared_pw,
                    wallet_balance=Decimal(rng.choice(["0.00", "0.00", "50.00", "120.00", "250.00"])),
                )
            )
        if new_users:
            app_user.objects.bulk_create(new_users, batch_size=1000)

        customer_pool = list(app_user.objects.filter(email__endswith="@fruitables.customer").order_by("id"))
        self.stdout.write(f"Customer pool ready: {len(customer_pool)} distinct customers ({time.time() - t0:.2f}s)")

        # Assign customers to 50,000 slots: every customer gets >= 1 order + repeat orders (Pareto-like realistic curve)
        cust_assignments = list(customer_pool)
        cust_weights = [rng.paretovariate(1.6) for _ in customer_pool]
        remaining_cust_slots = target_orders - len(cust_assignments)
        if remaining_cust_slots > 0:
            cust_assignments.extend(rng.choices(customer_pool, weights=cust_weights, k=remaining_cust_slots))
        else:
            cust_assignments = cust_assignments[:target_orders]
        rng.shuffle(cust_assignments)

        # Assign payment methods cleanly
        pm_assignments = rng.choices(PAYMENT_METHODS, weights=PAYMENT_WEIGHTS, k=target_orders)

        # Precompute calendar date pool (2026-01-01 to 2026-12-15 = 349 days)
        start_d = date(2026, 1, 1)
        end_d = date(2026, 12, 15)
        days = []
        day_weights = []
        cur_d = start_d
        while cur_d <= end_d:
            days.append(cur_d)
            w = 1.0
            if cur_d.weekday() >= 5:
                w *= 1.25  # Busier weekends
            if cur_d.month in (5, 10, 11, 12):
                w *= 1.15  # Summer peak mangoes & festive autumn/winter
            day_weights.append(w)
            cur_d += timedelta(days=1)

        # Spread 50,000 timestamps across Jan 1 - Dec 15 and sort chronologically so Order IDs follow date order cleanly
        timestamps = []
        chosen_days = rng.choices(days, weights=day_weights, k=target_orders)
        for d in chosen_days:
            hour = rng.choices(
                [7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22],
                weights=[3, 5, 7, 8, 7, 6, 5, 4, 5, 6, 8, 10, 11, 9, 5, 2],
                k=1,
            )[0]
            minute = rng.randint(0, 59)
            second = rng.randint(0, 59)
            timestamps.append(datetime(d.year, d.month, d.day, hour, minute, second, tzinfo=IST))
        timestamps.sort()

        # Precompute seasonal product weights for fast O(1) weighted choice per season
        season_prods = {"winter": [], "summer": [], "monsoon": []}
        season_weights = {"winter": [], "summer": [], "monsoon": []}
        season_cod_prods = {"winter": [], "summer": [], "monsoon": []}
        season_cod_weights = {"winter": [], "summer": [], "monsoon": []}
        cod_prod_ids = {p.id for p in under_500_products}

        for s_name in ("winter", "summer", "monsoon"):
            for p in all_products:
                if p.season_tag == s_name:
                    w = 5.2
                elif p.season_tag == "all_year":
                    w = 2.6
                else:
                    w = 0.45
                if p.is_bestseller:
                    w *= 2.3
                if p.is_trending:
                    w *= 1.8
                if p.is_featured:
                    w *= 1.3
                season_prods[s_name].append(p)
                season_weights[s_name].append(w)
                if p.id in cod_prod_ids:
                    season_cod_prods[s_name].append(p)
                    season_cod_weights[s_name].append(w)

        # Load seeded tiered coupons and track per-customer 1-time redemption
        public_coupons = sorted(
            Coupon.objects.filter(user__isnull=True, active=True, max_uses_per_user=1),
            key=lambda c: c.min_cart_value,
            reverse=True,
        )
        used_coupon_by_user = {}

        # Guarantee EVERY product (all 544!) appears at least multiple times
        # Assign each product 4 mandatory slots distributed nicely into its matching season window
        mandatory_slots = {}  # order_idx -> [products]
        non_cod_indices = [i for i, pm in enumerate(pm_assignments) if pm != "COD"]
        season_order_indices = {"winter": [], "summer": [], "monsoon": []}
        for idx in non_cod_indices:
            season_order_indices[_season_bucket(timestamps[idx].month)].append(idx)

        all_shuffled_prods = list(all_products)
        for rep in range(4):
            rng.shuffle(all_shuffled_prods)
            for p in all_shuffled_prods:
                pref_s = p.season_tag if p.season_tag in ("winter", "summer", "monsoon") else ("winter", "summer", "monsoon")[rep % 3]
                pool_idx = season_order_indices[pref_s] or non_cod_indices
                target_idx = rng.choice(pool_idx)
                mandatory_slots.setdefault(target_idx, []).append(p)

        # Assign consistent primary home address per customer (with occasional alternate addresses for variety)
        cust_home_addr = {
            c.id: rng.choice(AHMEDABAD_LOCATIONS)
            for c in customer_pool
        }

        orders_to_insert = []
        items_payload_per_order = []  # parallel list of tuples per order until Order PKs are assigned

        for i in range(target_orders):
            cust = cust_assignments[i]
            created_dt = timestamps[i]
            s_bucket = _season_bucket(created_dt.month)
            pm = pm_assignments[i]
            is_cod = (pm == "COD")

            # Build line items
            forced = mandatory_slots.get(i, [])
            line_items = []
            subtotal = Decimal("0.00")
            seen_pids = set()

            if is_cod:
                target_cnt = rng.choices([1, 2], weights=[62, 38], k=1)[0]
                picks = rng.choices(season_cod_prods[s_bucket], weights=season_cod_weights[s_bucket], k=target_cnt)
                for p in picks:
                    if p.id in seen_pids:
                        continue
                    v_choices = [(lbl, pr) for lbl, pr in prod_variants[p.id] if pr <= Decimal("250")]
                    if not v_choices:
                        v_choices = [min(prod_variants[p.id], key=lambda x: x[1])]
                    v_lbl, unit_pr = rng.choice(v_choices)
                    max_q = max(1, int((Decimal("495") - subtotal) // unit_pr))
                    if subtotal + unit_pr > Decimal("500"):
                        continue
                    qty = rng.randint(1, min(3, max_q))
                    line_tot = (unit_pr * qty).quantize(Decimal("0.01"))
                    subtotal += line_tot
                    seen_pids.add(p.id)
                    line_items.append((p, v_lbl, unit_pr, qty, line_tot))
                if not line_items:
                    p = rng.choice(season_cod_prods[s_bucket])
                    v_lbl, unit_pr = min(prod_variants[p.id], key=lambda x: x[1])
                    line_items.append((p, v_lbl, unit_pr, 1, unit_pr))
                    subtotal = unit_pr
            else:
                target_cnt = max(len(forced), rng.choices([1, 2, 3, 4, 5], weights=[18, 34, 26, 14, 8], k=1)[0])
                picks = list(forced)
                if len(picks) < target_cnt:
                    picks.extend(rng.choices(season_prods[s_bucket], weights=season_weights[s_bucket], k=(target_cnt - len(picks))))
                for p in picks:
                    if p.id in seen_pids:
                        continue
                    v_lbl, unit_pr = rng.choice(prod_variants[p.id])
                    qty = rng.choices([1, 2, 3, 4], weights=[58, 26, 11, 5], k=1)[0]
                    line_tot = (unit_pr * qty).quantize(Decimal("0.01"))
                    subtotal += line_tot
                    seen_pids.add(p.id)
                    line_items.append((p, v_lbl, unit_pr, qty, line_tot))

            shipping = Decimal("50.00") if (Decimal("0.00") < subtotal < Decimal("500.00")) else Decimal("0.00")

            coupon_code = ""
            discount = Decimal("0.00")
            if public_coupons and subtotal >= Decimal("500.00") and rng.random() < 0.28:
                used_set = used_coupon_by_user.setdefault(cust.id, set())
                for cp in public_coupons:
                    if subtotal >= cp.min_cart_value and cp.name not in used_set:
                        coupon_code = cp.name
                        discount = Decimal(str(cp.price_off))
                        used_set.add(cp.name)
                        break

            tip = rng.choices([0, 10, 20, 30], weights=[72, 13, 10, 5], k=1)[0]
            grand_total = max(Decimal("0.00"), (subtotal + shipping - discount + Decimal(tip)).quantize(Decimal("0.01")))

            is_instant = rng.random() < 0.72
            delivery_type = "Instant" if is_instant else "Scheduled"
            delivery_slot = "Instant (Packing 3-4 mins, Delivery 5 mins)" if is_instant else rng.choice(SCHEDULED_SLOTS)
            eta_dt = created_dt + (timedelta(minutes=9) if is_instant else timedelta(hours=3))
            partner_name, partner_phone = rng.choice(DELIVERY_PARTNERS)

            # Address: 80% customer's saved home/work address, 20% secondary location
            addr, area, zipc = cust_home_addr[cust.id] if rng.random() < 0.8 else rng.choice(AHMEDABAD_LOCATIONS)
            name_parts = cust.name.split(" ", 1)
            fn = name_parts[0]
            ln = name_parts[1] if len(name_parts) > 1 else "Patel"

            # ~5.5% cancelled rate, remaining Delivered
            is_cancelled = rng.random() < 0.055
            if is_cancelled:
                order_status = "Cancelled"
                payment_status = "Cancelled"
                cancelled_at = created_dt + timedelta(minutes=rng.randint(2, 18))
                cancel_reason = rng.choice(CANCEL_REASONS)
                rzp_id = f"pay_Fru26{i + 1:07d}" if not is_cod else ""
                if is_cod:
                    refund_status = "No Refund Needed (COD)"
                    refund_deadline = None
                elif rng.random() < 0.55:
                    refund_status = "Credited to Fruitables Wallet (Instant)"
                    refund_deadline = None
                else:
                    refund_status = "Refund Initiated (Within 30 Days)"
                    refund_deadline = cancelled_at + timedelta(days=30)
                loc_note = "Order cancelled by customer"
            else:
                order_status = "Delivered"
                payment_status = "COD" if is_cod else "Paid"
                cancelled_at = None
                cancel_reason = ""
                refund_status = ""
                refund_deadline = None
                rzp_id = "" if is_cod else f"pay_Fru26{i + 1:07d}"
                loc_note = f"Delivered to your location ({addr}, {area}, Ahmedabad)"

            orders_to_insert.append(
                Order(
                    user_id=cust.id,
                    first_name=fn,
                    last_name=ln,
                    company=rng.choice(COMPANIES),
                    address=addr,
                    city=area,
                    country="India",
                    zipcode=zipc,
                    mobile=cust.phoneno,
                    email=cust.email,
                    order_note="",
                    total_amount=grand_total,
                    coupon_code=coupon_code,
                    discount_amount=discount,
                    delivery_type=delivery_type,
                    delivery_slot=delivery_slot,
                    delivery_tip=tip,
                    delivery_instructions="",
                    wallet_used=Decimal("0.00"),
                    order_status=order_status,
                    estimated_delivery_at=eta_dt,
                    delivery_partner_name=partner_name,
                    delivery_partner_phone=partner_phone,
                    current_location_note=loc_note,
                    payment_method=pm,
                    payment_status=payment_status,
                    razorpay_payment_id=rzp_id,
                    refund_status=refund_status,
                    cancellation_reason=cancel_reason,
                    cancelled_at=cancelled_at,
                    refund_deadline=refund_deadline,
                    created_at=created_dt,
                )
            )
            items_payload_per_order.append((cust.id, created_dt, line_items))

        self.stdout.write(f"Prepared {len(orders_to_insert)} Order payloads in RAM ({time.time() - t0:.2f}s). Inserting into {connection.vendor}...")

        if connection.vendor == "sqlite" and not connection.in_atomic_block:
            try:
                with connection.cursor() as cur:
                    cur.execute("PRAGMA synchronous = NORMAL;")
                    cur.execute("PRAGMA temp_store = MEMORY;")
            except Exception:
                pass

        with transaction.atomic():
            created_orders = Order.objects.bulk_create(orders_to_insert, batch_size=2500)

        self.stdout.write(f"Inserted {len(created_orders)} Order rows ({time.time() - t0:.2f}s). Preparing OrderItems...")

        order_items_to_insert = []
        for ord_obj, (uid, created_dt, lines) in zip(created_orders, items_payload_per_order):
            for p, v_lbl, unit_pr, qty, line_tot in lines:
                order_items_to_insert.append(
                    OrderItem(
                        order_id=ord_obj.id,
                        user_id=uid,
                        product_id=p.id,
                        product_name=p.products_name,
                        variant_label=v_lbl,
                        product_price=unit_pr,
                        quantity=qty,
                        total_price=line_tot,
                        purchased_at=created_dt,
                    )
                )

        with transaction.atomic():
            # Insert OrderItems in clean batches to keep memory steady
            batch_sz = 5000
            for start in range(0, len(order_items_to_insert), batch_sz):
                OrderItem.objects.bulk_create(order_items_to_insert[start : start + batch_sz], batch_size=2500)

        elapsed = time.time() - t0
        self.stdout.write(
            self.style.SUCCESS(
                f"Seeded {len(created_orders)} Order(s) & {len(order_items_to_insert)} OrderItem(s) across "
                f"{len(customer_pool)} customer(s) in {elapsed:.2f}s!"
            )
        )
