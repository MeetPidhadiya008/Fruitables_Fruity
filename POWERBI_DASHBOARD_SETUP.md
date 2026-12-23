# Fruitables — Live Power BI & Admin Operations Dashboard Setup Guide

Your Django backend now automatically emits live order & cancellation events and exposes secured Power BI JSON feeds plus a built-in Live Operations Monitor at **`http://127.0.0.1:8000/admin-dashboard/`** (login with your Django Admin staff account).

---

## 1. Environment Variables (`settings.py`)

Set these variables before starting the server if you want real-time cloud push into Microsoft Power BI Service or external Power BI Desktop pulls:

```powershell
# Power BI Service Streaming / Push Dataset REST URL (for real-time push on every order/cancel)
$env:POWERBI_PUSH_URL = "https://api.powerbi.com/beta/<workspace-id>/datasets/<dataset-id>/rows?key=<push-key>"
$env:POWERBI_PUSH_ENABLED = "True"

# Secret API Key for Power BI Desktop / Gateway to pull JSON feeds cleanly
$env:POWERBI_API_KEY = "your-strong-random-powerbi-api-key"

# Optional: Embed your published Power BI Report directly inside /admin-dashboard/
$env:POWERBI_EMBED_URL = "https://app.powerbi.com/view?r=..."
```

To backfill all existing orders into your Power BI Push Dataset once connected:

```powershell
python manage.py sync_powerbi_history
```

---

## 2. Power BI Service Real-Time Streaming Dataset Schema (Live Seconds-Level Push)

In **Microsoft Power BI Service (`https://app.powerbi.com`)**:
1. Open your Workspace -> **+ New** -> **Streaming dataset** -> choose **API**.
2. Name the dataset **`FruitablesOrdersLive`** and enable **Historic data analysis = ON**.
3. Define these exact fields matching `myapp/powerbi_sync.py`:

| Field Name | Data Type |
|---|---|
| `event_id` | Text |
| `event_type` | Text |
| `event_timestamp` | DateTime |
| `order_id` | Number |
| `customer_name` | Text |
| `city` | Text |
| `country` | Text |
| `order_status` | Text |
| `payment_method` | Text |
| `payment_status` | Text |
| `total_amount` | Number |
| `discount_amount` | Number |
| `delivery_tip` | Number |
| `wallet_used` | Number |
| `bank_refundable_amount` | Number |
| `wallet_refund_amount` | Number |
| `net_revenue` | Number |
| `is_cancelled` | Number |
| `is_delivered` | Number |
| `is_active` | Number |
| `delivery_type` | Text |
| `delivery_slot` | Text |
| `coupon_code` | Text |
| `refund_status` | Text |
| `cancellation_reason` | Text |
| `item_summary` | Text |
| `total_items_qty` | Number |
| `created_at` | DateTime |
| `cancelled_at` | DateTime |

4. Copy the generated **Push URL**, set it as `POWERBI_PUSH_URL`, and restart Django. Every new order (`ORDER_PLACED` / `PAYMENT_PAID`), delivery (`ORDER_DELIVERED`), and cancellation (`ORDER_CANCELLED`) will appear immediately in Power BI.

---

## 3. Power BI Desktop Power Query (M) Pull Scripts (Full History + Items)

In **Power BI Desktop** -> **Get Data** -> **Blank Query** -> **Advanced Editor**:

### Query 1: `Orders`
```powerquery
let
    Source = Json.Document(
        Web.Contents(
            "http://127.0.0.1:8000/api/admin/powerbi/orders/",
            [Headers = [#"X-PBI-API-Key" = "your-strong-random-powerbi-api-key"]]
        )
    ),
    OrdersTable = Table.FromRecords(Source),
    Typed = Table.TransformColumnTypes(OrdersTable, {
        {"order_id", Int64.Type},
        {"total_amount", type number},
        {"discount_amount", type number},
        {"delivery_tip", type number},
        {"wallet_used", type number},
        {"bank_refundable_amount", type number},
        {"wallet_refund_amount", type number},
        {"net_revenue", type number},
        {"is_cancelled", Int64.Type},
        {"is_delivered", Int64.Type},
        {"is_active", Int64.Type},
        {"total_items_qty", Int64.Type},
        {"created_at", type datetimezone},
        {"cancelled_at", type datetimezone}
    })
in
    Typed
```

### Query 2: `OrderItems`
```powerquery
let
    Source = Json.Document(
        Web.Contents(
            "http://127.0.0.1:8000/api/admin/powerbi/order-items/",
            [Headers = [#"X-PBI-API-Key" = "your-strong-random-powerbi-api-key"]]
        )
    ),
    ItemsTable = Table.FromRecords(Source),
    Typed = Table.TransformColumnTypes(ItemsTable, {
        {"order_item_id", Int64.Type},
        {"order_id", Int64.Type},
        {"is_cancelled", Int64.Type},
        {"quantity", Int64.Type},
        {"unit_price", type number},
        {"total_price", type number},
        {"purchased_at", type datetimezone}
    })
in
    Typed
```

Link `Orders[order_id]` (1) -> `OrderItems[order_id]` (*).

---

## 4. Recommended DAX Measures for Power BI

```dax
Total Orders = DISTINCTCOUNT(Orders[order_id])

Cancelled Orders Count =
CALCULATE(DISTINCTCOUNT(Orders[order_id]), Orders[is_cancelled] = 1)

Cancellation Rate % =
DIVIDE([Cancelled Orders Count], [Total Orders], 0)

Active Orders Count =
CALCULATE(DISTINCTCOUNT(Orders[order_id]), Orders[is_active] = 1)

Delivered Orders Count =
CALCULATE(DISTINCTCOUNT(Orders[order_id]), Orders[is_delivered] = 1)

Gross Revenue = SUM(Orders[total_amount])

Cancelled / Refunded Value =
CALCULATE(SUM(Orders[total_amount]), Orders[is_cancelled] = 1)

Net Revenue = SUM(Orders[net_revenue])

Instant Wallet Refunds = SUM(Orders[wallet_refund_amount])

30-Day Bank Refunds Pending = SUM(Orders[bank_refundable_amount])
```
