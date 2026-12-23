# 🤖 Fruity — Fruitables Virtual Assistant Guide

**Fruity** is Fruitables' bilingual, live-database-grounded virtual assistant (`Gujarati`, `Romanized Gujarati / Gujlish`, `Hindi / Hinglish`, and `English`). It sits across every page of the storefront as a floating widget (`#fruity-launcher-btn`) and integrates directly with **Django Models**, **Customer Orders**, **Contact FAQs (`#faq-section`)**, and the **Admin Dashboard**.

---

## 1. Key Capabilities

1. **Live Database Grounding (Zero Hardcoded Prices/Stock/Offers)**
   - Reads real-time pricing, variants (`250g`, `500g`, `1kg`), live stock status (`stock_qty`), seasonal availability (`display_season`), farm origins (`display_harvest_info`), and storage tips (`display_storage_tip`) from `new_products`.
   - Reads active promo codes dynamically from the `Coupon` table.
   - Reads bilingual store-managed Q&As dynamically from `BotFAQ`.
   - Reads live order status/ETA securely for authenticated owners from `Order` (`_build_tracking_payload`), preventing unauthorized access to other users' orders.

2. **Multilingual Auto-Detection & Explicit Language Selector**
   - Header language pills (`Auto` | `ગુજરાતી` | `हिंदी` | `English`) in `_fruity_bot_widget.html` allow instant switching persisted via `localStorage` (`fruitables_fruity_lang_v1`), alongside automatic detection for **Gujarati Unicode**, **Gujlish**, **Hindi / Hinglish**, and **English**.
   - Bottom-right docked launcher (`#fruity-launcher-btn` at `bottom: 24px; right: 24px`) replaces the legacy back-to-top arrow and syncs seamlessly with the website-wide **Day / Night (`#site-theme-toggle`)** theme switcher.

3. **Guided Multi-Turn Flows (One Question at a Time)**
   - **Delivery / Pincode Check**: Confirms `₹50` delivery fee (`FREE` at `₹500+`), Instant Express (`9–10 mins` across Ahmedabad `380xxx`), and scheduled slots (`7 AM – 10 AM`, `12 PM – 3 PM`, `5 PM – 8 PM`).
   - **Order Tracking & Address/Cancel Rules**: Looks up Order ID live, shows dispatch & address-edit eligibility (editable before `Out for Delivery`; cancellable before delivery).
   - **Complaint + Photo Upload Flow**: Apologizes first, asks Order ID, then collects issue details + optional damaged fruit photo (`/api/bot/chat/` multipart upload stored under `media/bot_complaints/`) and logs it into `BotQuestionLog` & `ContactMessage` for 24-hour resolution.
   - **Product Suggestion Flow**: Asks purpose (`Juice`, `Salad`, `Fasting`, `Kids`, `Gifting`) and recommends 2–3 in-stock live catalog products.

4. **Strict Safety Guardrails**
   - **Credential Protection**: Detects accidental card numbers (13–19 digits), CVVs, OTPs, UPI PINs, or passwords, **redacts them (`[REDACTED SENSITIVE INPUT]`) before database logging**, and warns visitors never to share secrets in chat.
   - **No Medical Advice**: Redirects diabetes/BP/allergy/pregnancy medical queries to doctors or dietitians while sharing only general nutrition context.
   - **No Invented Facts**: If an item is not listed in `new_products` (e.g., an unstocked item) or info cannot be verified, Fruity refuses to fabricate prices/stock, points to customer care (`+91 6355971775` / `meetpidhadiya@gmail.com`), and flags `needs_review=True` in `BotQuestionLog`.
   - **Off-Topic & Prompt Injection Shield**: Steers unrelated/coding/jailbreak prompts politely back to Fruitables groceries.

---

## 2. Optional Gemini AI API Enhancement

Fruity's deterministic grounded engine works **100% offline/locally** with zero API cost. If you also want generative handling for nuanced freeform questions via **Google Gemini (`gemini-2.5-flash`)**, set:

```powershell
$env:GEMINI_API_KEY="your-gemini-api-key"
```

Strict deterministic rules, live DB catalog grounding, and PII redaction always run **before** any external LLM call.

---

## 3. Architecture & Key Files

| Component | File |
|---|---|
| Database Models (`BotFAQ`, `BotQuestionLog`) | [`myapp/models.py`](myapp/models.py) |
| Seeded FAQs Migration (10 bilingual FAQs) | [`myapp/migrations/0037_seed_bot_faqs.py`](myapp/migrations/0037_seed_bot_faqs.py) |
| Fruity Assistant Engine & Guardrails | [`myapp/fruity_bot.py`](myapp/fruity_bot.py) |
| Chat / Feedback / Reset / FAQ Endpoints | [`myapp/views.py`](myapp/views.py) & [`myapp/urls.py`](myapp/urls.py) |
| Floating Widget Template, JS & Styles | [`_fruity_bot_widget.html`](myapp/templates/_fruity_bot_widget.html), [`fruity_bot.js`](myapp/static/js/fruity_bot.js), [`style.css`](myapp/static/css/style.css) |
| Contact Page Bilingual FAQ Accordion | [`contact.html`](myapp/templates/contact.html) |
| Admin Question Review & 1-Click FAQ Promotion | [`myapp/admin.py`](myapp/admin.py) & [`admin_live_dashboard.html`](myapp/templates/admin_live_dashboard.html) |

---

## 4. Expanding FAQs from Real Customer Questions

1. Visit **Live Admin Dashboard** (`/admin-dashboard/`) -> **Fruity Bot — New / Unanswered Customer Questions** card, OR open **Django Admin** -> **Fruity Question Logs** (`/admin/myapp/botquestionlog/?needs_review__exact=1`).
2. Select new customer questions and run the admin action **"Promote selected questions into Fruity FAQ drafts"**.
3. Review/edit the bilingual Gujarati + English answer inside **Fruity FAQs**, mark **Is Active**, and it appears immediately on `/contact#faq-section` and in Fruity's FAQ matcher!
