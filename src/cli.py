"""CLI: status / smoke / once / use-address."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.lavka_client import (  # noqa: E402
    LavkaClient,
    apply_saved_address,
    load_session,
    save_session,
    session_path,
)
from src.order_pipeline import load_app_config, run_once  # noqa: E402
from src.holiday_blackout import (  # noqa: E402
    check_purchase_blackout,
    load_cleared_seasons,
    load_holidays,
    mark_season_reconciled,
)


def _config_path(args: argparse.Namespace) -> Path:
    return Path(args.config).expanduser() if args.config else ROOT / "config.yaml"


async def cmd_status(args: argparse.Namespace) -> int:
    cfg = _config_path(args)
    if cfg.exists():
        app = load_app_config(cfg)
        root = ROOT
        holidays = load_holidays(root / str(app.get("holidays_path") or "holidays.yaml"))
        cleared = load_cleared_seasons(
            root / str(app.get("reconciliation_path") or "reconciliation.yaml")
        )
        blackout = check_purchase_blackout(holidays=holidays, cleared_seasons=cleared)
        if blackout:
            print(f"purchase_blackout: YES — {blackout.message}")
        else:
            print("purchase_blackout: no")
        for s in holidays:
            print(
                f"  season {s.id}: pause from {s.start - timedelta(days=s.stop_days_before)} "
                f"({s.stop_days_before}d before), chag {s.start}..{s.end}, "
                f"cleared={'yes' if s.id in cleared else 'no'}"
            )

    session = load_session()
    print(f"session_file: {session_path()}")
    print(f"authenticated: {session.is_authenticated()}")
    print(f"location_set: {session.location.is_set()}")
    print(f"location: {session.location.to_dict()}")
    ad = session.context.get("additionalData") or {}
    print(f"address: {ad.get('city')} {ad.get('street')} {ad.get('house')} flat={ad.get('flat')}")
    if not session.is_authenticated():
        return 1
    try:
        async with LavkaClient(session) as client:
            addrs = await client.list_addresses()
            print(f"saved_addresses: {len(addrs)}")
            for a in addrs[:10]:
                print(f"  - {a.get('label') or a.get('short_address')} ({a.get('lat')}, {a.get('lon')})")
            orders = await client.tracked_orders()
            print(f"active_orders: {len(orders)}")
            for o in orders[:5]:
                print(f"  - {o}")
    except Exception as exc:
        print(f"api_error: {exc}")
        return 1
    return 0


async def cmd_smoke(args: argparse.Namespace) -> int:
    session = load_session()
    if not session.is_authenticated() or not session.location.is_set():
        print("Need cookies + location. import_cookies + use-address first.")
        return 1
    query = args.query or "молоко"
    async with LavkaClient(session) as client:
        hits = await client.search(query, limit=5)
    print(json.dumps(hits, ensure_ascii=False, indent=2))
    return 0 if hits else 2


async def cmd_use_address(args: argparse.Namespace) -> int:
    session = load_session()
    if not session.is_authenticated():
        print("Not authenticated.")
        return 1
    async with LavkaClient(session) as client:
        addrs = await client.list_addresses()
    if not addrs:
        print("No saved Lavka addresses. Set one in the Lavka app, or pass --lat/--lon.")
        return 1
    if args.label:
        match = next(
            (
                a
                for a in addrs
                if args.label.casefold() in str(a.get("label") or "").casefold()
                or args.label.casefold() in str(a.get("short_address") or "").casefold()
            ),
            None,
        )
    else:
        match = addrs[0]
    if not match:
        print("Address not found. Available:")
        for a in addrs:
            print(f"  - {a.get('label') or a.get('short_address')}")
        return 1
    apply_saved_address(session, match)
    path = save_session(session)
    print(f"Using: {match.get('label') or match.get('short_address')} → {path}")
    return 0


async def cmd_once(args: argparse.Namespace) -> int:
    cfg = _config_path(args)
    if not cfg.exists():
        example = ROOT / "config.example.yaml"
        print(f"Missing {cfg}. Copy {example} → config.yaml and edit.")
        return 1
    dry = True if args.dry_run else (False if args.live else None)
    result = await run_once(root=ROOT, config_path=cfg, dry_run=dry)
    print(json.dumps(
        {
            "dry_run": result.dry_run,
            "placed": result.placed,
            "order_id": result.order_id,
            "payment_status": result.payment_status,
            "total": result.total,
            "matched": len(result.matches),
            "skipped": [
                {"id": m.item.id, "reason": m.skip_reason} for m in result.skipped
            ],
            "errors": result.errors,
        },
        ensure_ascii=False,
        indent=2,
    ))
    return 0 if not result.errors else 2


async def cmd_reconcile(args: argparse.Namespace) -> int:
    cfg = _config_path(args)
    app = load_app_config(cfg) if cfg.exists() else {}
    recon_path = ROOT / str(app.get("reconciliation_path") or "reconciliation.yaml")
    season_id = args.season
    holidays = load_holidays(ROOT / str(app.get("holidays_path") or "holidays.yaml"))
    known = {s.id for s in holidays}
    if season_id not in known:
        print(f"Unknown season {season_id!r}. Known: {', '.join(sorted(known)) or '(none)'}")
        return 1
    mark_season_reconciled(recon_path, season_id)
    print(f"Marked reconciled: {season_id} → {recon_path}")
    print("Обновите stock.yaml остатками перед следующим заказом.")
    return 0


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="lavka-autopilot")
    parser.add_argument("--config", help="Path to config.yaml")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("status", help="Session + address + active orders")
    p_smoke = sub.add_parser("smoke", help="Search smoke test")
    p_smoke.add_argument("query", nargs="?", default="молоко")

    p_addr = sub.add_parser("use-address", help="Pin a saved Lavka address into session")
    p_addr.add_argument("--label", help="Address label substring")

    p_once = sub.add_parser("once", help="Run whitelist order pipeline")
    g = p_once.add_mutually_exclusive_group()
    g.add_argument("--dry-run", action="store_true", help="Force dry-run (no pay)")
    g.add_argument("--live", action="store_true", help="Force live pay (overrides config)")

    p_recon = sub.add_parser(
        "reconcile",
        help="Снять паузу после праздника (после сверки остатков в stock.yaml)",
    )
    p_recon.add_argument("--season", required=True, help="Season id, e.g. sukkot_2026")

    args = parser.parse_args(argv)
    if args.cmd == "status":
        raise SystemExit(asyncio.run(cmd_status(args)))
    if args.cmd == "smoke":
        raise SystemExit(asyncio.run(cmd_smoke(args)))
    if args.cmd == "use-address":
        raise SystemExit(asyncio.run(cmd_use_address(args)))
    if args.cmd == "once":
        raise SystemExit(asyncio.run(cmd_once(args)))
    if args.cmd == "reconcile":
        raise SystemExit(asyncio.run(cmd_reconcile(args)))
    raise SystemExit(2)


if __name__ == "__main__":
    main()
