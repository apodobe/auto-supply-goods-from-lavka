"""Thin factory around yandex_lavka_mcp.LavkaClient + session config."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from yandex_lavka_mcp.client import LavkaClient
from yandex_lavka_mcp.config import (
    DEFAULT_CONTEXT,
    Config,
    Location,
    load_config as load_lavka_session,
    save_config as save_lavka_session,
)
from yandex_lavka_mcp.errors import LavkaAuthError, LavkaApiError, LavkaConfigError, LavkaError

__all__ = [
    "LavkaClient",
    "LavkaAuthError",
    "LavkaApiError",
    "LavkaConfigError",
    "LavkaError",
    "Config",
    "Location",
    "load_session",
    "save_session",
    "session_path",
    "apply_app_address",
    "apply_saved_address",
]


def session_path() -> Path:
    override = os.environ.get("LAVKA_SESSION_PATH") or os.environ.get(
        "YANDEX_LAVKA_MCP_CONFIG_PATH"
    )
    if override:
        return Path(override).expanduser()
    return Path.home() / ".config" / "yandex-lavka-mcp" / "config.json"


def load_session() -> Config:
    path = session_path()
    inline = os.environ.get("YANDEX_LAVKA_MCP_CONFIG_JSON")
    if inline:
        return load_lavka_session()
    if path.exists():
        # yandex-lavka-mcp reads its own path; point it at ours via env if needed
        os.environ.setdefault("YANDEX_LAVKA_MCP_CONFIG_DIR", str(path.parent))
        with path.open(encoding="utf-8") as fh:
            data = json.load(fh)
        context = dict(DEFAULT_CONTEXT)
        context.update(data.get("context") or {})
        return Config(
            cookies=dict(data.get("cookies") or {}),
            headers=dict(data.get("headers") or {}),
            location=Location.from_dict(data.get("location")),
            context=context,
            base_url=data.get("base_url"),
            endpoints=dict(data.get("endpoints") or {}),
        )
    return load_lavka_session()


def save_session(config: Config) -> Path:
    os.environ.setdefault("YANDEX_LAVKA_MCP_CONFIG_DIR", str(session_path().parent))
    return save_lavka_session(config)


def apply_app_address(config: Config, address: dict[str, Any], *, web_city: str = "213") -> None:
    """Merge address block from app config.yaml into Lavka session context."""
    config.context["webCity"] = str(web_city)
    lat = address.get("lat")
    lon = address.get("lon")
    if lat is not None and lon is not None:
        config.location = Location(
            lat=float(lat),
            lon=float(lon),
            address_id=address.get("address_id"),
            label=address.get("label") or config.location.label,
        )
    ad = dict(config.context.get("additionalData") or {})
    for key in ("city", "street", "house", "flat", "entrance", "floor", "comment", "doorcode"):
        if address.get(key) is not None:
            ad[key] = address[key]
    if ad:
        config.context["additionalData"] = ad
    if address.get("place_id"):
        config.context["placeId"] = address["place_id"]
    if address.get("payment_method_id"):
        config.context["paymentMethodId"] = address["payment_method_id"]


def apply_saved_address(config: Config, saved: dict[str, Any]) -> None:
    """Apply one favorite-address record from LavkaClient.list_addresses()."""
    config.location = Location(
        lat=saved.get("lat"),
        lon=saved.get("lon"),
        address_id=saved.get("address_id"),
        label=saved.get("label") or saved.get("short_address"),
    )
    ad = {
        "city": saved.get("city") or "",
        "street": saved.get("street") or "",
        "house": str(saved.get("house") or ""),
        "flat": str(saved.get("flat") or ""),
        "entrance": str(saved.get("entrance") or ""),
        "floor": str(saved.get("floor") or ""),
        "comment": saved.get("comment") or "",
    }
    config.context["additionalData"] = ad
    if saved.get("place_id"):
        config.context["placeId"] = saved["place_id"]
    if saved.get("country"):
        config.context["country"] = saved["country"]
