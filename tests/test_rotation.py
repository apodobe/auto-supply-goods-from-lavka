"""Tests for alternate_group rotation."""

from __future__ import annotations

from pathlib import Path

from src.matcher import WhitelistItem
from src.rotation import apply_alternate_groups, load_rotation_state


def _item(item_id: str, group: str | None = None) -> WhitelistItem:
    return WhitelistItem(
        id=item_id,
        name=item_id,
        product_id="x",
        slug="slug",
        alternate_group=group,
    )


def test_rotation_picks_one_per_group(tmp_path: Path):
    rotation = tmp_path / "rotation.yaml"
    items = [
        _item("soap"),
        _item("pasta_a", "pasta_barilla"),
        _item("pasta_b", "pasta_barilla"),
        _item("pasta_c", "pasta_barilla"),
    ]
    first = apply_alternate_groups(items, rotation)
    pasta_ids = [i.id for i in first if i.alternate_group]
    assert pasta_ids == ["pasta_a"]
    assert any(i.id == "soap" for i in first)

    second = apply_alternate_groups(items, rotation)
    assert [i.id for i in second if i.alternate_group] == ["pasta_b"]

    third = apply_alternate_groups(items, rotation)
    assert [i.id for i in third if i.alternate_group] == ["pasta_c"]

    fourth = apply_alternate_groups(items, rotation)
    assert [i.id for i in fourth if i.alternate_group] == ["pasta_a"]
    assert load_rotation_state(rotation)["pasta_barilla"] == 1
