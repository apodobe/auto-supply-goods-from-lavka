"""Holiday purchase blackout logic."""

from __future__ import annotations

from datetime import date

from src.holiday_blackout import (
    BlackoutPhase,
    HolidaySeason,
    check_purchase_blackout,
    load_cleared_seasons,
    load_holidays,
)


def test_no_blackout_before_window():
    seasons = [
        HolidaySeason(
            id="sukkot_2026",
            name="Суккот",
            stop_days_before=7,
            start=date(2026, 10, 4),
            end=date(2026, 10, 11),
        )
    ]
    assert check_purchase_blackout(
        today=date(2026, 9, 20), holidays=seasons, cleared_seasons=set()
    ) is None


def test_pre_holiday_blackout():
    seasons = [
        HolidaySeason(
            id="pesach_2027",
            name="Песах",
            stop_days_before=14,
            start=date(2027, 4, 21),
            end=date(2027, 4, 28),
        )
    ]
    status = check_purchase_blackout(
        today=date(2027, 4, 10), holidays=seasons, cleared_seasons=set()
    )
    assert status is not None
    assert status.phase is BlackoutPhase.PRE_HOLIDAY
    assert status.season_id == "pesach_2027"


def test_post_holiday_requires_reconciliation():
    seasons = [
        HolidaySeason(
            id="sukkot_2026",
            name="Суккот",
            stop_days_before=7,
            start=date(2026, 10, 4),
            end=date(2026, 10, 11),
        )
    ]
    status = check_purchase_blackout(
        today=date(2026, 10, 15), holidays=seasons, cleared_seasons=set()
    )
    assert status is not None
    assert status.phase is BlackoutPhase.AWAITING_RECONCILIATION

    assert (
        check_purchase_blackout(
            today=date(2026, 10, 15),
            holidays=seasons,
            cleared_seasons={"sukkot_2026"},
        )
        is None
    )


def test_load_holidays_file(tmp_path):
    path = tmp_path / "holidays.yaml"
    path.write_text(
        """
seasons:
  - id: test
    name: Test
    stop_days_before: 7
    start: "2026-01-10"
    end: "2026-01-12"
""",
        encoding="utf-8",
    )
    seasons = load_holidays(path)
    assert len(seasons) == 1
    assert seasons[0].stop_days_before == 7


def test_load_cleared_seasons(tmp_path):
    path = tmp_path / "reconciliation.yaml"
    path.write_text(
        """
cleared_seasons:
  - sukkot_2025
""",
        encoding="utf-8",
    )
    assert load_cleared_seasons(path) == {"sukkot_2025"}
