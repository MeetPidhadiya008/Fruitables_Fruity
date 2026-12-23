# Fruitables_Fruity

[![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Django](https://img.shields.io/badge/Django-5.2.10-092E20?logo=django&logoColor=white)](https://www.djangoproject.com/)
[![PostgreSQL](https://img.shields.io/badge/Database-PostgreSQL-336791?logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![Vercel](https://img.shields.io/badge/Deploy-Vercel-000000?logo=vercel&logoColor=white)](https://vercel.com/)

**Fruitables_Fruity** is a hardened, cloud-ready full-stack Django e-commerce platform for fresh fruits, organic vegetables, leafy greens, herbs, and exotic produce — complete with the **Fruity** bilingual virtual assistant (`Gujarati`, `Gujlish`, `Hindi/Hinglish`, `English`), interactive 3D product hover & fly-to-basket animations, real-time Swiggy-style order tracking, Razorpay + Fruitables Wallet + COD checkout, pure-Python vector PDF invoices, and a Dark/Light Live Operations & Power BI Admin Dashboard.

---

## Key Features

### Storefront & 3D Interactive UX
- **Glassmorphic 2026 Botanical UI** ([`myapp/static/css/style.css`](myapp/static/css/style.css)) with responsive Day / Night theme switching across mobile and desktop.
- **3D Product Hover & Fly-to-Basket Physics** ([`myapp/static/js/main.js`](myapp/static/js/main.js)): pointer-tracked perspective tilt, rotating fruit imagery, and parabolic Bezier cart-drop animation with particle burst.
- **544 Unique Produce Items** with `250g`, `500g`, and `1kg` pack weight variants, seasonal tags, farm origins, storage tips, and daily midnight stock refill (`max_stock = 500`, `MAX_PER_ORDER = 25`).
- **AJAX Shop, Search & Filters**: instant filtering by category, trending chips, min/max price, season, and in-stock toggle, plus live home telemetry (`/api/live-stats/`).
- **450 Verified Testimonials Directory** (`/testimonial`, `/api/testimonials/`) with rating filter, search, and AJAX pagination.

### Fruity — Multilingual Grounded Virtual Assistant
- Floating widget across every page supporting **Auto**, **Gujarati**, **Hindi**, and **English** (see [`FRUITY_BOT_GUIDE.md`](FRUITY_BOT_GUIDE.md)).
- Grounded directly in live database tables (`new_products`, `Coupon`, `BotFAQ`, `Order`) — never invents prices or stock.
- Automatic credential redaction (card numbers, CVVs, OTPs, UPI PINs, passwords) before logging to `BotQuestionLog`.
- Optional `GEMINI_API_KEY` enhancement via Gemini REST API (`gemini-2.5-flash`).

### Checkout, Live Order Tracking, Refunds & Invoices
- **Atomic Checkout** (`/chackout`, `/place-order/`) using `transaction.atomic()` and `select_for_update()` row locks across product stock and wallet balance.
- **Payment Options**: Online (**Razorpay** checkout with HMAC-SHA256 verification when `RAZORPAY_KEY_SECRET` is configured), **Fruitables Wallet**, **Coupons**, and **Cash on Delivery (COD)** (`subtotal <= ₹500`).
- **Live Order Tracking** (`/track-order/<order_id>/`): `Packing` -> `Packed` -> `Out for Delivery` -> `Delivered`, with pre-dispatch address/phone edits.
- **Cancellations & Refunds** (`/refunds/`): Instant Wallet Credit or 30-Day Bank Refund with automatic stock restoration.
- **Pure-Python Vector PDF Invoices** (`/order/<order_id>/download-pdf/` via [`myapp/pdf_invoice.py`](myapp/pdf_invoice.py)).

### Live Admin & Power BI Operations Dashboard
- Executive dark/light dashboard at `/admin-dashboard/` (staff login required) with live KPIs, SVG donut & bar charts, cancellation/refund tracker, and Fruity question review.
- Secured JSON feeds (`/api/admin/powerbi/orders/`, `/order-items/`, `/summary/`) guarded by staff session or `X-PBI-API-Key` / Bearer auth (see [`POWERBI_DASHBOARD_SETUP.md`](POWERBI_DASHBOARD_SETUP.md)).

---

## Security Design

This repository contains **zero hardcoded secrets, passwords, API keys, or local database dumps**:
- All credentials (`DJANGO_SECRET_KEY`, `DATABASE_URL`, `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, SMTP credentials, `POWERBI_API_KEY`, `GEMINI_API_KEY`) are loaded strictly from environment variables (encrypted **Secret** variables on Vercel).
- `.env`, `*.key`, `*.pem`, `db.sqlite3`, `qa_screenshots/`, and temporary upload directories are excluded via [`.gitignore`](.gitignore).
- Passwords are stored using Django's cryptographic hashing (`make_password` / `check_password`).
- Password reset OTPs use `secrets.randbelow()` with 5-minute expiration and brute-force attempt lockouts; payment & Power BI tokens use constant-time `secrets.compare_digest()`.
- `DEBUG` fails closed (`False`) automatically when deployed on Vercel; raw SMTP exceptions are never exposed to users when `DEBUG=False`.
- `CSRF_TRUSTED_ORIGINS`, `SECURE_PROXY_SSL_HEADER`, `SESSION_COOKIE_SECURE`, `CSRF_COOKIE_SECURE`, `X_FRAME_OPTIONS = 'DENY'`, and `SECURE_CONTENT_TYPE_NOSNIFF = True` are enforced in production.
- Fruity Chat redacts accidental sensitive inputs (card/CVV/OTP/PIN/password patterns) before storing analytics logs.

> **Production Payment Note:** For real-money transactions, always configure both `RAZORPAY_KEY_ID` and `RAZORPAY_KEY_SECRET` in your hosting environment variables so HMAC-SHA256 signature verification is strictly enforced.

---

## Project Structure

```text
Fruitables_Fruity/
├── manage.py
├── requirements.txt
├── vercel.json                 # Minimal Vercel Django Function config
├── .env.example                # Blank template (never commit .env)
├── .gitignore
├── README.md
├── FRUITY_BOT_GUIDE.md
├── POWERBI_DASHBOARD_SETUP.md
├── media/
│   └── new_products/           # 544 catalog images (served via Vercel CDN)
├── myproject/
│   ├── settings.py             # Env-driven config, DATABASE_URL, WhiteNoise, Vercel guards
│   ├── urls.py
│   ├── wsgi.py
│   └── asgi.py
└── myapp/
    ├── models.py               # 16 database models + daily stock refill logic
    ├── views.py                # Storefront, AJAX, checkout, tracking, refunds, Bot & BI APIs
    ├── urls.py                 # All URL routes
    ├── admin.py
    ├── apps.py                 # CSV sync disabled automatically on serverless Vercel
    ├── middleware.py           # Daily 12:05 AM IST refill cycle
    ├── concurrency.py          # DB admission control & retry helpers
    ├── fruity_bot.py           # Bilingual live-DB virtual assistant & guardrails
    ├── pdf_invoice.py          # Pure-Python A4 vector PDF invoice engine
    ├── powerbi_sync.py         # Real-time Power BI push & aggregator
    ├── order_csv_sync.py       # Optional local CSV export engine
    ├── static/                 # CSS, JS, fonts, images
    ├── templates/              # Responsive storefront, auth, tracking & admin templates
    └── migrations/
```

---

## Local Setup

```bash
# 1. Clone the repository
git clone https://github.com/MeetPidhadiya008/Fruitables_Fruity.git
cd Fruitables_Fruity

# 2. Create virtual environment & install dependencies
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS/Linux:
source .venv/bin/activate

pip install -r requirements.txt

# 3. Configure environment variables
cp .env.example .env
# Edit .env and set DJANGO_SECRET_KEY (and DATABASE_URL / PostgreSQL if desired)

# 4. Run migrations & seed catalog
python manage.py migrate
python manage.py seed_catalog_500
python manage.py createsuperuser

# 5. Start development server
python manage.py runserver
```

Visit:
- Storefront: `http://127.0.0.1:8000/`
- Admin Operations Dashboard: `http://127.0.0.1:8000/admin-dashboard/`
- Django Admin: `http://127.0.0.1:8000/admin/`

---

## Environment Variables (Vercel & Local)

| Variable | Required on Vercel | Purpose |
|---|---|---|
| `DJANGO_DEBUG` | Yes (`False`) | Disables debug mode in production |
| `DJANGO_SECRET_KEY` | Yes (Secret) | 50+ char random Django signing key |
| `DATABASE_URL` | Yes (Secret) | Pooled PostgreSQL URL (Neon / Supabase) |
| `DJANGO_ALLOWED_HOSTS` | Optional | Defaults include `.vercel.app` & `VERCEL_URL` |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | Optional | Defaults include `https://*.vercel.app` |
| `ENABLE_ORDER_CSV_SYNC` | No (`False`) | Keep `False` on serverless read-only disk |
| `RAZORPAY_KEY_ID` | Optional | Razorpay checkout Key ID (`rzp_test_...` / `rzp_live_...`) |
| `RAZORPAY_KEY_SECRET` | Optional (Secret) | Razorpay secret for HMAC signature verification |
| `DJANGO_EMAIL_HOST_USER` | Optional | Gmail address for OTP & Contact emails |
| `DJANGO_EMAIL_HOST_PASSWORD` | Optional (Secret) | Gmail App Password (never use account password) |
| `POWERBI_API_KEY` | Optional (Secret) | Auth key for `/api/admin/powerbi/*` JSON feeds |
| `POWERBI_PUSH_URL` | Optional (Secret) | Power BI Streaming Dataset REST endpoint |
| `POWERBI_EMBED_URL` | Optional | Embedded Power BI report URL |
| `GEMINI_API_KEY` | Optional (Secret) | Optional Gemini enhancement for Fruity Bot |

---

## Deploying to Vercel (Free Hobby Tier)

1. Push this repository to GitHub (never commit `.env`).
2. Import the repository on [Vercel](https://vercel.com/) — Vercel auto-detects Django from `manage.py`, `myproject/wsgi.py`, and `requirements.txt`.
3. Provision a free PostgreSQL database via **Vercel Marketplace** (e.g., **Neon Postgres** or **Supabase**) — this automatically injects `DATABASE_URL`.
4. Add `DJANGO_DEBUG=False`, `DJANGO_SECRET_KEY`, and optional `RAZORPAY_*` / SMTP / `GEMINI_API_KEY` variables as **Secret** environment variables in **Project Settings -> Environment Variables**.
5. Run database migrations against your cloud `DATABASE_URL` once from your machine:
   ```bash
   python manage.py migrate
   python manage.py createsuperuser
   ```
6. Redeploy on Vercel. All 544 product images in `media/new_products/` are automatically bundled into `STATIC_ROOT` (`staticfiles/media/new_products/`) and served directly from the Vercel CDN (`/static/media/...`).

> **Note:** Vercel Hobby (free) is intended for personal, learning, portfolio, and demo projects. Use Vercel Pro for commercial production stores. Serverless filesystems are read-only, so runtime photo uploads (profile avatars / complaint photos) are gracefully skipped on Vercel demo hosting while all product catalog images load from CDN.

---

## Authors & Credits
- **Designed & Developed by:** Meet Pidhadiya
- **Distributed by:** Code Vibe Innovation (Samudra Complex, C.G Road, Ahmedabad)
