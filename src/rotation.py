"""Round-robin pick one whitelist row per alternate_group per order run."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import yaml

if TYPE_CHECKING:
    from src.matcher import WhitelistItem


def load_rotation_state(path: Path) -> dict[str, int]:
    if not path.exists():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    groups = data.get("groups") or {}
    return {str(k): int(v) for k, v in groups.items()}


def save_rotation_state(path: Path, groups: dict[str, int]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        yaml.safe_dump({"groups": groups}, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )


def apply_alternate_groups(
    items: list[WhitelistItem],
    rotation_path: Path,
    *,
    persist: bool = True,
) -> list[WhitelistItem]:
    """Keep one item per alternate_group (round-robin); pass through others unchanged."""
    grouped: dict[str, list[WhitelistItem]] = {}
    passthrough: list[WhitelistItem] = []

    for item in items:
        group = item.alternate_group
        if group:
            grouped.setdefault(group, []).append(item)
        else:
            passthrough.append(item)

    if not grouped:
        return items

    state = load_rotation_state(rotation_path)
    picked: list[WhitelistItem] = []

    for group in sorted(grouped):
        members = sorted(grouped[group], key=lambda x: x.id)
        idx = state.get(group, 0) % len(members)
        picked.append(members[idx])
        if persist:
            state[group] = (idx + 1) % len(members)

    if persist:
        save_rotation_state(rotation_path, state)

    return passthrough + picked
