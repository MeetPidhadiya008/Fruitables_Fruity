from django.db.models import Sum
from .models import CartItem, Wishlist, app_user


def cart_and_wishlist_counts(request):
    """Provide per-user cart, wishlist counts, cart item map, and wallet balance to all HTML templates."""
    if request.path.startswith("/api/"):
        return {
            "wishlist_count": 0,
            "cart_count": 0,
            "cart_map": {},
            "wallet_balance": 0,
        }

    user_id = request.session.get("user_id")
    if not user_id:
        return {
            "wishlist_count": 0,
            "cart_count": 0,
            "cart_map": {},
            "wallet_balance": 0,
        }

    wishlist_count = Wishlist.objects.filter(user_id=user_id).count()
    cart_rows = list(
        CartItem.objects.filter(cart__user_id=user_id).values(
            "id", "product_id", "variant_label", "quantity"
        )
    )
    cart_map = {}
    db_cart_qty = 0

    if cart_rows:
        for row in cart_rows:
            qty = int(row["quantity"] or 0)
            if qty <= 0:
                continue
            db_cart_qty += qty
            lbl = (row["variant_label"] or "").strip()
            key = f"{row['product_id']}__{lbl.lower()}"
            cart_map[key] = {
                "item_id": row["id"],
                "product_id": row["product_id"],
                "variant_label": lbl,
                "quantity": qty,
            }
    else:
        session_cart = request.session.get(f"cart_{user_id}", {})
        for _, item in session_cart.items():
            qty = int(item.get("quantity", 0) or 0)
            pid = item.get("product_id")
            if qty > 0 and pid:
                db_cart_qty += qty
                lbl = (item.get("variant_label") or "").strip()
                key = f"{pid}__{lbl.lower()}"
                cart_map[key] = {
                    "item_id": None,
                    "product_id": int(pid),
                    "variant_label": lbl,
                    "quantity": qty,
                }

    wallet_balance = (
        app_user.objects.filter(id=user_id).values_list("wallet_balance", flat=True).first() or 0
    )

    return {
        "wishlist_count": wishlist_count,
        "cart_count": db_cart_qty,
        "cart_map": cart_map,
        "wallet_balance": wallet_balance,
    }
