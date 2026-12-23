"""Pure-Python vector PDF invoice generator for Fruitables customer orders."""

from decimal import Decimal
import re
from django.utils import timezone


PAGE_WIDTH = 595.28   # A4 points
PAGE_HEIGHT = 841.89
MARGIN_X = 40.0
CONTENT_WIDTH = PAGE_WIDTH - (2 * MARGIN_X)
BOTTOM_MARGIN = 58.0


def _sanitize_pdf_text(value):
    """Normalize text to WinAnsi (cp1252) and escape PDF string literals."""
    text = str(value or "")
    replacements = {
        "₹": "Rs. ",
        "—": "-",
        "–": "-",
        "’": "'",
        "‘": "'",
        "“": '"',
        "”": '"',
        "•": "*",
        "\u00a0": " ",
        "\r": " ",
        "\n": " ",
    }
    for src, dst in replacements.items():
        text = text.replace(src, dst)
    text = re.sub(r"\s+", " ", text).strip()
    return text.encode("cp1252", errors="replace").decode("cp1252")


def _pdf_literal(value):
    safe = _sanitize_pdf_text(value)
    safe = safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    return f"({safe})"


def _approx_text_width(text, size, bold=False):
    """Approximate Helvetica string width in points for right-alignment."""
    factor = 0.56 if bold else 0.52
    narrow = sum(1 for ch in text if ch in ".,:;!|ijlItrf ()[]-'")
    wide = sum(1 for ch in text if ch in "MWm@%&")
    normal = len(text) - narrow - wide
    return size * (normal * factor + narrow * 0.28 + wide * 0.78)


def _wrap_text(text, max_width, size, bold=False):
    clean = _sanitize_pdf_text(text)
    if not clean:
        return []
    words = clean.split(" ")
    lines = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip() if current else word
        if _approx_text_width(candidate, size, bold=bold) <= max_width or not current:
            current = candidate
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def _fmt_money(amount):
    val = Decimal(str(amount or 0)).quantize(Decimal("0.01"))
    return f"Rs. {val}"


class _PdfCanvas:
    """Minimal multi-page vector PDF writer with Helvetica & Helvetica-Bold."""

    def __init__(self):
        self.pages = []
        self._ops = []

    def start_page(self):
        if self._ops:
            self.pages.append("\n".join(self._ops))
        self._ops = []

    def rect(self, x, y_bottom, w, h, fill_rgb=None, stroke_rgb=None, line_width=0.75):
        if fill_rgb and stroke_rgb:
            self._ops.append(
                f"q {line_width:.2f} w {fill_rgb[0]:.3f} {fill_rgb[1]:.3f} {fill_rgb[2]:.3f} rg "
                f"{stroke_rgb[0]:.3f} {stroke_rgb[1]:.3f} {stroke_rgb[2]:.3f} RG "
                f"{x:.2f} {y_bottom:.2f} {w:.2f} {h:.2f} re B Q"
            )
        elif fill_rgb:
            self._ops.append(
                f"q {fill_rgb[0]:.3f} {fill_rgb[1]:.3f} {fill_rgb[2]:.3f} rg "
                f"{x:.2f} {y_bottom:.2f} {w:.2f} {h:.2f} re f Q"
            )
        elif stroke_rgb:
            self._ops.append(
                f"q {line_width:.2f} w {stroke_rgb[0]:.3f} {stroke_rgb[1]:.3f} {stroke_rgb[2]:.3f} RG "
                f"{x:.2f} {y_bottom:.2f} {w:.2f} {h:.2f} re S Q"
            )

    def line(self, x1, y1, x2, y2, rgb=(0.82, 0.85, 0.87), width=0.6):
        self._ops.append(
            f"q {width:.2f} w {rgb[0]:.3f} {rgb[1]:.3f} {rgb[2]:.3f} RG "
            f"{x1:.2f} {y1:.2f} m {x2:.2f} {y2:.2f} l S Q"
        )

    def text(self, x, y, value, size=10, bold=False, rgb=(0.13, 0.15, 0.16)):
        font = "/F2" if bold else "/F1"
        lit = _pdf_literal(value)
        self._ops.append(
            f"BT {font} {size:.2f} Tf {rgb[0]:.3f} {rgb[1]:.3f} {rgb[2]:.3f} rg "
            f"1 0 0 1 {x:.2f} {y:.2f} Tm {lit} Tj ET"
        )

    def text_right(self, x_right, y, value, size=10, bold=False, rgb=(0.13, 0.15, 0.16)):
        sanitized = _sanitize_pdf_text(value)
        w = _approx_text_width(sanitized, size, bold=bold)
        self.text(x_right - w, y, sanitized, size=size, bold=bold, rgb=rgb)

    def build_bytes(self):
        if self._ops:
            self.pages.append("\n".join(self._ops))
            self._ops = []

        total_pages = len(self.pages)
        # Append consistent footer onto every page
        final_streams = []
        for idx, body in enumerate(self.pages, start=1):
            footer_canvas = _PdfCanvas()
            footer_canvas._ops = [body]
            footer_canvas.line(MARGIN_X, 42.0, PAGE_WIDTH - MARGIN_X, 42.0, rgb=(0.85, 0.88, 0.90), width=0.6)
            footer_canvas.text(
                MARGIN_X,
                28.0,
                "Thank you for shopping with Fruitables! Contact: meetpidhadiya008@gmail.com | +91 6355971775",
                size=8,
                rgb=(0.45, 0.48, 0.52),
            )
            footer_canvas.text_right(
                PAGE_WIDTH - MARGIN_X,
                28.0,
                f"Page {idx} of {total_pages}",
                size=8,
                bold=True,
                rgb=(0.45, 0.48, 0.52),
            )
            final_streams.append("\n".join(footer_canvas._ops))

        objects = []
        page_obj_nums = []

        # 1: Catalog, 2: Pages, 3: F1 Helvetica, 4: F2 Helvetica-Bold
        objects.append(None)  # placeholder for Catalog
        objects.append(None)  # placeholder for Pages
        objects.append(
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"
        )
        objects.append(
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>"
        )

        for stream_text in final_streams:
            stream_bytes = stream_text.encode("cp1252", errors="replace")
            content_num = len(objects) + 1
            objects.append(
                f"<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii")
                + stream_bytes
                + b"\nendstream"
            )
            page_num = len(objects) + 1
            page_obj_nums.append(page_num)
            objects.append(
                (
                    f"<< /Type /Page /Parent 2 0 R "
                    f"/MediaBox [0 0 {PAGE_WIDTH:.2f} {PAGE_HEIGHT:.2f}] "
                    f"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> "
                    f"/Contents {content_num} 0 R >>"
                ).encode("ascii")
            )

        kids = " ".join(f"{n} 0 R" for n in page_obj_nums)
        objects[0] = b"<< /Type /Catalog /Pages 2 0 R >>"
        objects[1] = f"<< /Type /Pages /Kids [{kids}] /Count {len(page_obj_nums)} >>".encode("ascii")

        out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets = [0]
        for idx, obj_body in enumerate(objects, start=1):
            offsets.append(len(out))
            out.extend(f"{idx} 0 obj\n".encode("ascii"))
            out.extend(obj_body)
            out.extend(b"\nendobj\n")

        xref_offset = len(out)
        out.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
        out.extend(b"0000000000 65535 f \n")
        for off in offsets[1:]:
            out.extend(f"{off:010d} 00000 n \n".encode("ascii"))

        out.extend(
            (
                f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
                f"startxref\n{xref_offset}\n%%EOF\n"
            ).encode("ascii")
        )
        return bytes(out)


def _draw_header_banner(canvas, order, compact=False):
    brand_green = (0.506, 0.769, 0.031)  # #81c408
    if compact:
        canvas.rect(MARGIN_X, PAGE_HEIGHT - 68, CONTENT_WIDTH, 34, fill_rgb=brand_green)
        canvas.text(MARGIN_X + 14, PAGE_HEIGHT - 55, f"FRUITABLES  |  Order #{order.id} (Continued)", size=12, bold=True, rgb=(1, 1, 1))
        return PAGE_HEIGHT - 88

    canvas.rect(MARGIN_X, PAGE_HEIGHT - 102, CONTENT_WIDTH, 68, fill_rgb=brand_green)
    canvas.text(MARGIN_X + 16, PAGE_HEIGHT - 62, "FRUITABLES", size=22, bold=True, rgb=(1, 1, 1))
    canvas.text(
        MARGIN_X + 16,
        PAGE_HEIGHT - 84,
        "Fresh & Organic Grocery Store  |  Samudra Complex, C.G Road, Ahmedabad",
        size=8.5,
        rgb=(0.95, 0.99, 0.90),
    )
    canvas.text_right(PAGE_WIDTH - MARGIN_X - 16, PAGE_HEIGHT - 60, "ORDER INVOICE / RECEIPT", size=12.5, bold=True, rgb=(1, 1, 1))
    canvas.text_right(PAGE_WIDTH - MARGIN_X - 16, PAGE_HEIGHT - 82, f"Order #{order.id}", size=10.5, bold=True, rgb=(1, 1, 1))
    return PAGE_HEIGHT - 120


def _draw_table_header(canvas, y_top):
    header_bg = (0.93, 0.96, 0.87)
    canvas.rect(MARGIN_X, y_top - 22, CONTENT_WIDTH, 22, fill_rgb=header_bg, stroke_rgb=(0.78, 0.85, 0.68), line_width=0.6)
    y_text = y_top - 15
    canvas.text(MARGIN_X + 8, y_text, "#", size=9, bold=True)
    canvas.text(MARGIN_X + 32, y_text, "Item", size=9, bold=True)
    canvas.text(MARGIN_X + 255, y_text, "Pack", size=9, bold=True)
    canvas.text_right(MARGIN_X + 365, y_text, "Qty", size=9, bold=True)
    canvas.text_right(MARGIN_X + 440, y_text, "Price", size=9, bold=True)
    canvas.text_right(PAGE_WIDTH - MARGIN_X - 8, y_text, "Total", size=9, bold=True)
    return y_top - 24


def generate_order_invoice_pdf(order):
    """Build a crisp vector PDF invoice bytes payload for the given Order instance."""
    canvas = _PdfCanvas()
    canvas.start_page()
    y = _draw_header_banner(canvas, order, compact=False)

    created_local = timezone.localtime(order.created_at) if timezone.is_aware(order.created_at) else order.created_at
    order_date_str = created_local.strftime("%d %b %Y, %I:%M %p")

    # Billing & Order Metadata Card
    full_name = f"{order.first_name} {order.last_name}".strip()
    addr_lines = _wrap_text(
        f"{order.address}, {order.city} - {order.zipcode}, {order.country}",
        235,
        8.8,
    )
    left_lines = [full_name]
    if order.company:
        left_lines.append(order.company)
    left_lines.extend(addr_lines)
    left_lines.append(f"Phone: {order.mobile}")
    left_lines.append(f"Email: {order.email}")

    right_lines = [
        f"Order Date: {order_date_str}",
        f"Order Status: {order.order_status}",
        f"Payment: {order.payment_method} ({order.payment_status or 'Pending'})",
        f"Delivery: {order.delivery_type} - {order.delivery_slot}",
        f"Partner: {order.delivery_partner_name or 'Fruitables Express'}",
    ]
    if order.razorpay_payment_id:
        right_lines.append(f"Txn ID: {order.razorpay_payment_id}")

    card_rows = max(len(left_lines), len(right_lines))
    card_height = 28 + card_rows * 13 + 10
    card_bottom = y - card_height
    canvas.rect(
        MARGIN_X,
        card_bottom,
        CONTENT_WIDTH,
        card_height,
        fill_rgb=(0.98, 0.985, 0.99),
        stroke_rgb=(0.86, 0.88, 0.90),
        line_width=0.6,
    )
    canvas.line(MARGIN_X + 260, card_bottom + 8, MARGIN_X + 260, y - 8, rgb=(0.86, 0.88, 0.90), width=0.5)

    canvas.text(MARGIN_X + 12, y - 18, "BILLING & DELIVERY TO", size=8.5, bold=True, rgb=(0.35, 0.55, 0.02))
    cy = y - 34
    for idx, line_txt in enumerate(left_lines):
        canvas.text(MARGIN_X + 12, cy, line_txt, size=8.8, bold=(idx == 0))
        cy -= 13

    canvas.text(MARGIN_X + 274, y - 18, "ORDER & DISPATCH DETAILS", size=8.5, bold=True, rgb=(0.35, 0.55, 0.02))
    ry = y - 34
    for line_txt in right_lines:
        for wrapped in _wrap_text(line_txt, 226, 8.8)[:2]:
            canvas.text(MARGIN_X + 274, ry, wrapped, size=8.8)
            ry -= 13

    y = card_bottom - 18
    y = _draw_table_header(canvas, y)

    items = list(order.items.all())
    rows_to_draw = []
    if items:
        for i, item in enumerate(items, start=1):
            rows_to_draw.append({
                "idx": str(i),
                "name": item.product_name,
                "pack": item.variant_label or "1 kg",
                "qty": str(item.quantity),
                "price": _fmt_money(item.product_price),
                "total": _fmt_money(item.total_price),
            })
        items_subtotal = sum((Decimal(str(it.total_price or 0)) for it in items), Decimal("0.00"))
    else:
        rows_to_draw.append({
            "idx": "1",
            "name": f"Fruitables Order #{order.id}",
            "pack": "Standard",
            "qty": "1",
            "price": _fmt_money(order.total_amount),
            "total": _fmt_money(order.total_amount),
        })
        items_subtotal = Decimal(str(order.total_amount or 0))

    for row_idx, r in enumerate(rows_to_draw):
        name_lines = _wrap_text(r["name"], 212, 9.0) or [r["name"]]
        row_h = max(22, len(name_lines) * 12 + 10)
        if y - row_h < BOTTOM_MARGIN + 20:
            canvas.start_page()
            y = _draw_header_banner(canvas, order, compact=True)
            y = _draw_table_header(canvas, y)

        bg = (0.985, 0.99, 0.99) if row_idx % 2 == 1 else (1.0, 1.0, 1.0)
        canvas.rect(MARGIN_X, y - row_h, CONTENT_WIDTH, row_h, fill_rgb=bg)
        canvas.line(MARGIN_X, y - row_h, PAGE_WIDTH - MARGIN_X, y - row_h, rgb=(0.90, 0.92, 0.93), width=0.5)

        first_y = y - 15
        canvas.text(MARGIN_X + 8, first_y, r["idx"], size=8.8)
        for line_i, nline in enumerate(name_lines):
            canvas.text(MARGIN_X + 32, first_y - (line_i * 12), nline, size=9.0, bold=(line_i == 0))
        canvas.text(MARGIN_X + 255, first_y, r["pack"], size=8.5, rgb=(0.35, 0.38, 0.42))
        canvas.text_right(MARGIN_X + 365, first_y, r["qty"], size=8.8)
        canvas.text_right(MARGIN_X + 440, first_y, r["price"], size=8.8)
        canvas.text_right(PAGE_WIDTH - MARGIN_X - 8, first_y, r["total"], size=9.0, bold=True)
        y -= row_h

    # Reconcile totals cleanly with Order.total_amount
    grand_total = Decimal(str(order.total_amount or 0)).quantize(Decimal("0.01"))
    discount_amt = Decimal(str(order.discount_amount or 0)).quantize(Decimal("0.01"))
    tip_amt = Decimal(str(order.delivery_tip or 0)).quantize(Decimal("0.01"))
    wallet_amt = Decimal(str(order.wallet_used or 0)).quantize(Decimal("0.01"))
    if items:
        shipping_amt = max(Decimal("0.00"), (grand_total - items_subtotal - tip_amt + discount_amt).quantize(Decimal("0.01")))
    else:
        shipping_amt = Decimal("0.00")

    summary_lines = [
        ("Items Subtotal", _fmt_money(items_subtotal), False, (0.2, 0.22, 0.25)),
        ("Shipping Fee", "FREE" if shipping_amt <= 0 else _fmt_money(shipping_amt), False, (0.2, 0.22, 0.25)),
    ]
    if tip_amt > 0:
        summary_lines.append(("Delivery Partner Tip", _fmt_money(tip_amt), False, (0.2, 0.22, 0.25)))
    if discount_amt > 0:
        coupon_lbl = f"Coupon ({order.coupon_code})" if order.coupon_code else "Coupon Discount"
        summary_lines.append((coupon_lbl, f"- {_fmt_money(discount_amt)}", False, (0.10, 0.53, 0.22)))

    summary_h = 20 + len(summary_lines) * 15 + 28 + (30 if wallet_amt > 0 else 0)

    extra_notes = []
    if order.delivery_instructions:
        extra_notes.append(f"Delivery Instructions: {order.delivery_instructions}")
    if order.order_note:
        extra_notes.append(f"Customer Note: {order.order_note}")
    if order.refund_status:
        refund_line = f"Cancellation / Refund Status: {order.refund_status}"
        if order.refund_deadline:
            dl_local = timezone.localtime(order.refund_deadline) if timezone.is_aware(order.refund_deadline) else order.refund_deadline
            refund_line += f" (Expected by {dl_local.strftime('%d %b %Y')})"
        extra_notes.append(refund_line)
    if order.cancellation_reason:
        extra_notes.append(f"Cancellation Reason: {order.cancellation_reason}")

    wrapped_notes = []
    for note_entry in extra_notes:
        wrapped_notes.extend(_wrap_text(note_entry, CONTENT_WIDTH - 24, 8.6))
    notes_h = (len(wrapped_notes) * 12 + 18) if wrapped_notes else 0

    needed_below = summary_h + notes_h + 24
    if y - needed_below < BOTTOM_MARGIN:
        canvas.start_page()
        y = _draw_header_banner(canvas, order, compact=True)

    y -= 16
    box_x = PAGE_WIDTH - MARGIN_X - 245
    box_w = 245.0
    box_bottom = y - summary_h
    canvas.rect(
        box_x,
        box_bottom,
        box_w,
        summary_h,
        fill_rgb=(0.985, 0.99, 0.99),
        stroke_rgb=(0.84, 0.87, 0.89),
        line_width=0.6,
    )

    sy = y - 16
    for lbl, val, is_bold, rgb in summary_lines:
        canvas.text(box_x + 12, sy, lbl, size=9.0, bold=is_bold, rgb=rgb)
        canvas.text_right(box_x + box_w - 12, sy, val, size=9.0, bold=True, rgb=rgb)
        sy -= 15

    sy -= 4
    # Grand total highlight bar
    canvas.rect(box_x + 1, sy - 10, box_w - 2, 22, fill_rgb=(0.93, 0.96, 0.87))
    canvas.text(box_x + 12, sy - 2, "Grand Total", size=10.5, bold=True, rgb=(0.1, 0.14, 0.1))
    canvas.text_right(box_x + box_w - 12, sy - 2, _fmt_money(grand_total), size=10.5, bold=True, rgb=(0.30, 0.50, 0.02))
    sy -= 24

    if wallet_amt > 0:
        bal = max(Decimal("0.00"), (grand_total - wallet_amt).quantize(Decimal("0.01")))
        canvas.text(box_x + 12, sy, "Paid via Wallet", size=8.8, rgb=(0.10, 0.53, 0.22))
        canvas.text_right(box_x + box_w - 12, sy, f"- {_fmt_money(wallet_amt)}", size=8.8, bold=True, rgb=(0.10, 0.53, 0.22))
        sy -= 14
        canvas.text(box_x + 12, sy, f"Balance ({order.payment_method})", size=8.8, bold=True)
        canvas.text_right(box_x + box_w - 12, sy, _fmt_money(bal), size=8.8, bold=True)

    y = box_bottom - 16
    if wrapped_notes:
        note_bottom = y - notes_h
        canvas.rect(
            MARGIN_X,
            note_bottom,
            CONTENT_WIDTH,
            notes_h,
            fill_rgb=(0.99, 0.985, 0.96),
            stroke_rgb=(0.90, 0.85, 0.72),
            line_width=0.6,
        )
        ny = y - 14
        for nline in wrapped_notes:
            canvas.text(MARGIN_X + 12, ny, nline, size=8.6, rgb=(0.30, 0.27, 0.20))
            ny -= 12

    return canvas.build_bytes()
