"""Hard money / cart guards before submit."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass
class GuardVerdict:
    ok: bool
    reasons: list[str]


def check_preview(
    preview: dict[str, Any],
    *,
    max_order_total: float,
    min_items: int,
    allowed_product_ids: set[str],
) -> GuardVerdict:
    reasons: list[str] = []
    items = preview.get("items") or []
    if len(items) < min_items:
        reasons.append(f"cart has {len(items)} items, need >= {min_items}")

    total = preview.get("total")
    if total is None:
        reasons.append("cart total is missing")
    elif float(total) > float(max_order_total):
        reasons.append(f"total {total} > max_order_total {max_order_total}")

    if preview.get("available_for_checkout") is False:
        reasons.append(
            f"not available for checkout: {preview.get('checkout_blocked_reason') or 'unknown'}"
        )

    unavailable = preview.get("unavailable_items") or []
    if unavailable:
        reasons.append(f"unavailable on depot: {', '.join(unavailable)}")

    pm = preview.get("payment_method") or {}
    if not pm.get("id"):
        reasons.append("no payment method resolved")

    # only whitelist product ids may remain in cart
    foreign = [i for i in items if i.get("id") and i["id"] not in allowed_product_ids]
    if foreign:
        titles = ", ".join(str(i.get("title") or i.get("id")) for i in foreign)
        reasons.append(f"non-whitelist items in cart: {titles}")

    return GuardVerdict(ok=not reasons, reasons=reasons)
