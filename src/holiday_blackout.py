"""Pause autopilot before Pesach/Sukkot; resume after stock reconciliation."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import Enum
from pathlib import Path
from typing import Any

import yaml


class BlackoutPhase(str, Enum):
    PRE_HOLIDAY = "pre_holiday"
    DURING_HOLIDAY = "during_holiday"
    AWAITING_RECONCILIATION = "awaiting_reconciliation"


@dataclass(frozen=True)
class HolidaySeason:
    id: str
    name: str
    stop_days_before: int
    start: date
    end: date


@dataclass(frozen=True)
class BlackoutStatus:
    season_id: str
    season_name: str
    phase: BlackoutPhase
    blackout_from: date
    holiday_start: date
    holiday_end: date

    @property
    def message(self) -> str:
        if self.phase is BlackoutPhase.AWAITING_RECONCILIATION:
            return (
                f"После {self.season_name}: нужна сверка остатков "
                f"(stock.yaml + reconcile --season {self.season_id})"
            )
        if self.phase is BlackoutPhase.PRE_HOLIDAY:
            return (
                f"Пауза закупок: за {self.season_name} "
                f"(с {self.blackout_from}, до {self.holiday_end})"
            )
        return f"Пауза закупок: {self.season_name} ({self.holiday_start} — {self.holiday_end})"


def _parse_date(value: str) -> date:
    return date.fromisoformat(str(value).strip())


def _coerce_today(today: date | datetime | None) -> date:
    if today is None:
        return date.today()
    if isinstance(today, datetime):
        return today.date()
    return today


def load_holidays(path: Path) -> list[HolidaySeason]:
    if not path.exists():
        return []
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    seasons: list[HolidaySeason] = []
    for raw in data.get("seasons") or []:
        seasons.append(
            HolidaySeason(
                id=str(raw["id"]),
                name=str(raw.get("name") or raw["id"]),
                stop_days_before=int(raw.get("stop_days_before") or 0),
                start=_parse_date(raw["start"]),
                end=_parse_date(raw["end"]),
            )
        )
    return seasons


def load_cleared_seasons(reconciliation_path: Path) -> set[str]:
    if not reconciliation_path.exists():
        return set()
    data = yaml.safe_load(reconciliation_path.read_text(encoding="utf-8")) or {}
    return {str(x) for x in (data.get("cleared_seasons") or [])}


def check_purchase_blackout(
    *,
    today: date | datetime | None = None,
    holidays: list[HolidaySeason],
    cleared_seasons: set[str],
) -> BlackoutStatus | None:
    """Return active blackout, if any. Post-holiday hold until season is cleared."""
    day = _coerce_today(today)
    active: BlackoutStatus | None = None

    for season in holidays:
        blackout_from = season.start - timedelta(days=season.stop_days_before)
        if day < blackout_from:
            continue
        if season.id in cleared_seasons:
            continue
        if day <= season.end:
            if day < season.start:
                phase = BlackoutPhase.PRE_HOLIDAY
            else:
                phase = BlackoutPhase.DURING_HOLIDAY
            status = BlackoutStatus(
                season_id=season.id,
                season_name=season.name,
                phase=phase,
                blackout_from=blackout_from,
                holiday_start=season.start,
                holiday_end=season.end,
            )
            if active is None or status.blackout_from < active.blackout_from:
                active = status
        elif day > season.end:
            status = BlackoutStatus(
                season_id=season.id,
                season_name=season.name,
                phase=BlackoutPhase.AWAITING_RECONCILIATION,
                blackout_from=blackout_from,
                holiday_start=season.start,
                holiday_end=season.end,
            )
            if active is None:
                active = status

    return active


def mark_season_reconciled(reconciliation_path: Path, season_id: str) -> None:
    data: dict[str, Any] = {}
    if reconciliation_path.exists():
        data = yaml.safe_load(reconciliation_path.read_text(encoding="utf-8")) or {}
    cleared = [str(x) for x in (data.get("cleared_seasons") or [])]
    if season_id not in cleared:
        cleared.append(season_id)
    data["cleared_seasons"] = cleared
    data["last_reconciled"] = date.today().isoformat()
    data["last_season"] = season_id
    reconciliation_path.write_text(
        yaml.safe_dump(data, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
