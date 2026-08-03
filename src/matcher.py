"""Match whitelist rows to Lavka search hits."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Substitute:
    query: str
    prefer_title_contains: list[str] = field(default_factory=list)


@dataclass
class WhitelistItem:
    id: str
    name: str
    query: str = ""
    product_id: str | None = None
    slug: str | None = None
    qty: int = 1
    max_unit_price: float | None = None
    prefer_title_contains: list[str] = field(default_factory=list)
    substitutes: list[Substitute] = field(default_factory=list)
    category: str = "food"
    monthly_estimate: str | None = None
    alternate_group: str | None = None
    enabled: bool = True


@dataclass
class MatchResult:
    item: WhitelistItem
    product: dict[str, Any] | None
    used_substitute: bool = False
    substitute_query: str | None = None
    skip_reason: str | None = None


def load_whitelist(data: dict[str, Any]) -> list[WhitelistItem]:
    out: list[WhitelistItem] = []
    for raw in data.get("items") or []:
        subs = [
            Substitute(
                query=s["query"],
                prefer_title_contains=list(s.get("prefer_title_contains") or []),
            )
            for s in (raw.get("substitutes") or [])
        ]
        out.append(
            WhitelistItem(
                id=str(raw["id"]),
                name=str(raw.get("name") or raw["id"]),
                query=str(raw.get("query") or ""),
                product_id=raw.get("product_id"),
                slug=raw.get("slug"),
                qty=int(raw.get("qty") or 1),
                max_unit_price=(
                    float(raw["max_unit_price"]) if raw.get("max_unit_price") is not None else None
                ),
                prefer_title_contains=list(raw.get("prefer_title_contains") or []),
                substitutes=subs,
                category=str(raw.get("category") or "food"),
                monthly_estimate=raw.get("monthly_estimate"),
                alternate_group=raw.get("alternate_group"),
                enabled=bool(raw.get("enabled", True)),
            )
        )
    return out


def _title_ok(title: str, needles: list[str]) -> bool:
    t = title.casefold()
    return all(n.casefold() in t for n in needles)


def _pick_from_hits(
    hits: list[dict[str, Any]],
    *,
    prefer: list[str],
    max_unit_price: float | None,
) -> dict[str, Any] | None:
    candidates: list[dict[str, Any]] = []
    for h in hits:
        if not h.get("in_stock", True):
            continue
        title = str(h.get("title") or "")
        if prefer and not _title_ok(title, prefer):
            continue
        price = h.get("price")
        if max_unit_price is not None and price is not None and float(price) > max_unit_price:
            continue
        if not h.get("id"):
            continue
        candidates.append(h)
    if not candidates and prefer:
        # relax title filter, keep price/stock
        for h in hits:
            if not h.get("in_stock", True) or not h.get("id"):
                continue
            price = h.get("price")
            if max_unit_price is not None and price is not None and float(price) > max_unit_price:
                continue
            candidates.append(h)
    if not candidates:
        return None
    # prefer cheapest among matches
    return min(candidates, key=lambda x: float(x.get("price") or 1e12))


async def _get_product_with_retry(client: Any, slug: str) -> dict[str, Any]:
    delay = 1.0
    last_exc: Exception | None = None
    for attempt in range(5):
        try:
            return await client.get_product(slug)
        except Exception as exc:
            last_exc = exc
            if "429" not in str(exc) or attempt == 4:
                raise
            await asyncio.sleep(delay)
            delay *= 2
    assert last_exc is not None
    raise last_exc


async def match_item(client: Any, item: WhitelistItem) -> MatchResult:
    if not item.enabled:
        return MatchResult(item=item, product=None, skip_reason="disabled in whitelist")

    if item.product_id and item.slug:
        try:
            detail = await _get_product_with_retry(client, item.slug)
        except Exception as exc:
            return MatchResult(item=item, product=None, skip_reason=f"fixed card lookup failed: {exc}")
        price = detail.get("price")
        if item.max_unit_price is not None and price is not None and float(price) > item.max_unit_price:
            return MatchResult(
                item=item,
                product=None,
                skip_reason=f"price {price} above max {item.max_unit_price}",
            )
        if not detail.get("in_stock", True):
            return MatchResult(item=item, product=None, skip_reason="out of stock at depot")
        product = {**detail, "id": item.product_id}
        return MatchResult(item=item, product=product)

    if not item.query:
        return MatchResult(item=item, product=None, skip_reason="no product_id and no search query")

    attempts: list[tuple[str, list[str], bool]] = [
        (item.query, item.prefer_title_contains, False),
    ]
    for sub in item.substitutes:
        attempts.append((sub.query, sub.prefer_title_contains, True))

    last_reason = "not found"
    for query, prefer, is_sub in attempts:
        hits = await client.search(query, limit=20)
        picked = _pick_from_hits(hits, prefer=prefer, max_unit_price=item.max_unit_price)
        if picked:
            return MatchResult(
                item=item,
                product=picked,
                used_substitute=is_sub,
                substitute_query=query if is_sub else None,
            )
        if not hits:
            last_reason = f"no search hits for {query!r}"
        else:
            last_reason = f"no in-stock match under price for {query!r}"
    return MatchResult(item=item, product=None, skip_reason=last_reason)
