"""Shared persistent storage helpers for Quran Media."""
from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .const import DOMAIN

STORE_VERSION = 1
STORE_KEY = f"{DOMAIN}.user_sync"
STATE_DATA_KEY = "state_store"


async def async_load_store(hass: HomeAssistant) -> dict:
    domain_data = hass.data.setdefault(DOMAIN, {})
    cached = domain_data.get(STATE_DATA_KEY)
    if cached is not None:
        return cached
    store: Store[dict] = Store(hass, STORE_VERSION, STORE_KEY)
    loaded = await store.async_load() or {}
    loaded.setdefault("users", {})
    loaded.setdefault("sessions", {})
    domain_data[STATE_DATA_KEY] = loaded
    domain_data[f"{STATE_DATA_KEY}_helper"] = store
    return loaded


async def async_save_store(hass: HomeAssistant, data: dict) -> None:
    domain_data = hass.data.setdefault(DOMAIN, {})
    store: Store[dict] | None = domain_data.get(f"{STATE_DATA_KEY}_helper")
    if store is None:
        store = Store(hass, STORE_VERSION, STORE_KEY)
        domain_data[f"{STATE_DATA_KEY}_helper"] = store
    await store.async_save(data)
