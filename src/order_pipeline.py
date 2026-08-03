"""Whitelist → cart → preview → guards → (optional) pay."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from src.guards import check_preview
from src.holiday_blackout import (
    check_purchase_blackout,
    load_cleared_seasons,
    load_holidays,
)
from src.lavka_client import (
    LavkaAuthError,
    LavkaClient,
    LavkaError,
    apply_app_address,
    apply_saved_address,
    load_session,
    save_session,
)
from src.matcher import MatchResult, WhitelistItem, load_whitelist, match_item
from src.rotation import apply_alternate_groups
from src import notify


@dataclass
class PipelineResult:
    dry_run: bool
    placed: bool = False
    order_id: str | None = None
    payment_status: str | None = None
    redirect_url: str | None = None
    total: float | None = None
    matches: list[MatchResult] = field(default_factory=list)
    skipped: list[MatchResult] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    preview: dict[str, Any] | None = None


def load_app_config(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


def _load_dotenv(root: Path) -> None:
    env_path = root / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        key, val = key.strip(), val.strip().strip("'").strip('"')
        if key and key not in __import__("os").environ:
            __import__("os").environ[key] = val


def _format_match_line(m: MatchResult) -> str:
    p = m.product or {}
    sub = " [замена]" if m.used_substitute else ""
    return (
        f"• {m.item.name}{sub}: {p.get('title')} ×{m.item.qty} "
        f"@ {p.get('price')} ₽"
    )


async def _ensure_address(client: LavkaClient, config: Any, app: dict[str, Any]) -> None:
    addr = app.get("address") or {}
    config.context["webCity"] = str(app.get("web_city") or "213")
    if app.get("payment_method_id"):
        config.context["paymentMethodId"] = app["payment_method_id"]

    want_id = addr.get("address_id")
    label = addr.get("label")
    if want_id or label:
        saved = await client.list_addresses()
        match = None
        if want_id:
            match = next((a for a in saved if a.get("address_id") == want_id), None)
        if match is None and label:
            match = next(
                (
                    a
                    for a in saved
                    if label.casefold() in str(a.get("label") or "").casefold()
                    or label.casefold() in str(a.get("short_address") or "").casefold()
                ),
                None,
            )
        if match:
            apply_saved_address(config, match)
            # Enforce flat/floor from config if saved record misses them
            ad = config.context.setdefault("additionalData", {})
            for key in ("flat", "floor", "entrance", "comment"):
                if addr.get(key) is not None and addr.get(key) != "":
                    ad[key] = addr[key]
            save_session(config)
            return

    apply_app_address(config, addr, web_city=str(app.get("web_city") or "213"))
    save_session(config)



async def run_once(
    *,
    root: Path,
    config_path: Path,
    dry_run: bool | None = None,
) -> PipelineResult:
    _load_dotenv(root)
    app = load_app_config(config_path)
    if dry_run is None:
        dry_run = bool(app.get("dry_run", True))

    wl_path = root / str(app.get("whitelist_path") or "whitelist.yaml")
    whitelist = load_whitelist(yaml.safe_load(wl_path.read_text(encoding="utf-8")) or {})
    rotation_path = root / str(app.get("rotation_path") or "rotation.yaml")
    whitelist = apply_alternate_groups(whitelist, rotation_path)
    max_total = float(app.get("max_order_total") or 5000)
    min_items = int(app.get("min_items") or 1)
    quiet = bool((app.get("telegram") or {}).get("quiet_start", True))

    result = PipelineResult(dry_run=dry_run)

    holidays_path = root / str(app.get("holidays_path") or "holidays.yaml")
    reconciliation_path = root / str(app.get("reconciliation_path") or "reconciliation.yaml")
    blackout = check_purchase_blackout(
        holidays=load_holidays(holidays_path),
        cleared_seasons=load_cleared_seasons(reconciliation_path),
    )
    if blackout is not None:
        msg = blackout.message
        result.errors.append(msg)
        notify.send(f"Lavka autopilot: закупки на паузе.\n{msg}")
        return result

    session = load_session()
    if not session.is_authenticated():
        msg = "Lavka session missing/expired. Run: python scripts/import_cookies.py --header '...'"
        result.errors.append(msg)
        notify.send(f"Lavka autopilot: {msg}")
        return result

    try:
        # Resolve saved address into session before opening the working client.
        async with LavkaClient(session) as bootstrap:
            await _ensure_address(bootstrap, session, app)

        async with LavkaClient(session) as client:
            if not quiet:
                notify.send(f"Lavka autopilot: start ({'dry-run' if dry_run else 'LIVE'})")

            for item in whitelist:
                m = await match_item(client, item)
                if m.product:
                    result.matches.append(m)
                else:
                    result.skipped.append(m)
                await asyncio.sleep(0.4)

            if not result.matches:
                result.errors.append("no whitelist items matched")
                notify.send(_report(result, header="Lavka dry-run/order: nothing matched"))
                return result

            await client.clear_cart()
            allowed_ids: set[str] = set()
            landed: list[MatchResult] = []
            for m in result.matches:
                pid = m.product["id"]
                price = m.product.get("price")
                cart = await client.add_to_cart(
                    pid, m.item.qty, price=float(price) if price is not None else None
                )
                if any(i.get("id") == pid for i in (cart.get("items") or [])):
                    allowed_ids.add(pid)
                    landed.append(m)
                else:
                    m.skip_reason = "dropped by Lavka after add_to_cart"
                    result.skipped.append(m)
            result.matches = landed

            preview = await client.checkout_preview()
            for it in list(preview.get("items") or []):
                if it.get("unavailable_on_depot") and it.get("id"):
                    await client.set_cart_item(it["id"], 0)
                    allowed_ids.discard(it["id"])
            preview = await client.checkout_preview()
            result.preview = preview
            result.total = preview.get("total")

            # Hard check: delivery must match config address
            want = app.get("address") or {}
            got = preview.get("address") or {}
            if isinstance(got, dict) and want.get("street"):
                got_street = str(got.get("street") or "").casefold()
                want_street = str(want["street"]).casefold()
                got_house = str(got.get("house") or "").casefold()
                want_house = str(want.get("house") or "").casefold()
                if want_street not in got_street and got_street not in want_street:
                    msg = (
                        f"address mismatch: cart going to "
                        f"{got.get('street')} {got.get('house')} "
                        f"кв.{got.get('flat')}, expected "
                        f"{want.get('street')} {want.get('house')} "
                        f"кв.{want.get('flat')}"
                    )
                    result.errors.append(msg)
                    notify.send(_report(result, header="Lavka blocked: wrong address"))
                    return result
                if want_house and got_house and want_house != got_house:
                    msg = (
                        f"address house mismatch: got {got.get('house')}, "
                        f"expected {want.get('house')}"
                    )
                    result.errors.append(msg)
                    notify.send(_report(result, header="Lavka blocked: wrong address"))
                    return result
                if want.get("flat") and str(got.get("flat") or "") != str(want["flat"]):
                    msg = (
                        f"address flat mismatch: got кв.{got.get('flat')}, "
                        f"expected кв.{want.get('flat')}"
                    )
                    result.errors.append(msg)
                    notify.send(_report(result, header="Lavka blocked: wrong address"))
                    return result

            verdict = check_preview(
                preview,
                max_order_total=max_total,
                min_items=min_items,
                allowed_product_ids=allowed_ids,
            )
            if not verdict.ok:
                result.errors.extend(verdict.reasons)
                notify.send(_report(result, header="Lavka blocked by guards"))
                return result

            if dry_run:
                notify.send(_report(result, header="Lavka DRY-RUN OK (not paid)"))
                return result

            order = await client.place_order(
                confirmed_total=float(preview["total"]),
                expected_cart_version=preview.get("cart_version"),
            )
            result.placed = True
            result.order_id = order.get("order_id")
            result.payment_status = order.get("payment_status")
            result.redirect_url = order.get("redirect_url")

            if result.redirect_url or result.payment_status == "wait_user_action":
                notify.send(
                    _report(result, header="Lavka ORDER needs 3DS")
                    + f"\nOpen: {result.redirect_url}"
                )
            else:
                notify.send(_report(result, header="Lavka ORDER placed"))
            return result

    except LavkaAuthError as exc:
        result.errors.append(str(exc))
        notify.send(f"Lavka session error: {exc}\nRe-run import_cookies.py")
        return result
    except LavkaError as exc:
        result.errors.append(str(exc))
        notify.send(_report(result, header=f"Lavka error: {exc}"))
        return result


def _report(result: PipelineResult, *, header: str) -> str:
    lines = [header, f"mode={'dry-run' if result.dry_run else 'LIVE'}"]
    if result.preview:
        addr = result.preview.get("address") or {}
        if isinstance(addr, dict) and (addr.get("street") or addr.get("short_address")):
            lines.append(
                "address: "
                f"{addr.get('street') or addr.get('short_address')}, "
                f"{addr.get('house') or ''} "
                f"кв. {addr.get('flat') or '—'}"
            )
    if result.total is not None:
        lines.append(f"total: {result.total} ₽")
    if result.order_id:
        lines.append(f"order: {result.order_id} status={result.payment_status}")
    if result.matches:
        lines.append("items:")
        lines.extend(_format_match_line(m) for m in result.matches)
    if result.skipped:
        lines.append("skipped:")
        for m in result.skipped:
            lines.append(f"• {m.item.name}: {m.skip_reason}")
    if result.errors:
        lines.append("errors:")
        for e in result.errors:
            lines.append(f"• {e}")
    if result.preview and result.preview.get("eta") is not None:
        lines.append(f"eta: {result.preview.get('eta')}")
    return "\n".join(lines)
