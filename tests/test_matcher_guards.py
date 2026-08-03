"""Offline unit tests (no Lavka network)."""

from __future__ import annotations

from src.guards import check_preview
from src.matcher import _pick_from_hits, load_whitelist


def test_pick_prefers_cheapest_matching():
    hits = [
        {"id": "a", "title": "Молоко 2,5% Простоквашино", "price": 120, "in_stock": True},
        {"id": "b", "title": "Молоко 2,5% Домик", "price": 90, "in_stock": True},
        {"id": "c", "title": "Кефир 2,5%", "price": 80, "in_stock": True},
    ]
    picked = _pick_from_hits(hits, prefer=["молоко", "2,5"], max_unit_price=150)
    assert picked is not None
    assert picked["id"] == "b"


def test_pick_respects_max_price():
    hits = [
        {"id": "a", "title": "Молоко 2,5%", "price": 200, "in_stock": True},
    ]
    assert _pick_from_hits(hits, prefer=["молоко"], max_unit_price=150) is None


def test_load_whitelist_fixed_card():
    data = {
        "items": [
            {
                "id": "sugar",
                "name": "Сахар",
                "product_id": "abc123",
                "slug": "sahar-pesok-russkij-1-kilogram",
                "qty": 1,
                "max_unit_price": 120,
            }
        ]
    }
    items = load_whitelist(data)
    assert len(items) == 1
    assert items[0].product_id == "abc123"
    assert items[0].slug.endswith("1-kilogram")


def test_guards_block_over_budget_and_foreign():
    preview = {
        "items": [
            {"id": "ok", "title": "Milk"},
            {"id": "bad", "title": "Random snack"},
        ],
        "total": 9000,
        "available_for_checkout": True,
        "payment_method": {"id": "card1"},
        "unavailable_items": [],
    }
    v = check_preview(
        preview, max_order_total=5000, min_items=1, allowed_product_ids={"ok"}
    )
    assert not v.ok
    assert any("max_order_total" in r for r in v.reasons)
    assert any("non-whitelist" in r for r in v.reasons)


def test_guards_ok():
    preview = {
        "items": [{"id": "ok", "title": "Milk"}],
        "total": 300,
        "available_for_checkout": True,
        "payment_method": {"id": "card1"},
        "unavailable_items": [],
    }
    v = check_preview(
        preview, max_order_total=5000, min_items=1, allowed_product_ids={"ok"}
    )
    assert v.ok
