"""Quran Media integration for Home Assistant."""
from __future__ import annotations

from pathlib import Path
import logging

from homeassistant.components import frontend, panel_custom
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import DOMAIN, PANEL_ICON, PANEL_TITLE, PANEL_URL, STATIC_URL
from .playback_manager import MANAGER_KEY, QuranPlaybackManager
from .websocket import async_setup as async_setup_websocket

_LOGGER = logging.getLogger(__name__)
_FRONTEND_DIR = Path(__file__).parent / "frontend"
_PANEL_JS = f"{STATIC_URL}/quran-panel.js?v=0.16.1"


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Quran Media from a config entry."""
    domain_data = hass.data.setdefault(DOMAIN, {})
    domain_data[entry.entry_id] = {"language": entry.data.get("language", "eng")}

    if MANAGER_KEY not in domain_data:
        manager = QuranPlaybackManager(hass)
        domain_data[MANAGER_KEY] = manager
        await manager.async_start()

    if not domain_data.get("frontend_registered"):
        await hass.http.async_register_static_paths([
            StaticPathConfig(STATIC_URL, str(_FRONTEND_DIR), False)
        ])
        async_setup_websocket(hass)
        try:
            await panel_custom.async_register_panel(
                hass,
                webcomponent_name="quran-media-panel",
                frontend_url_path=PANEL_URL,
                module_url=_PANEL_JS,
                sidebar_title=PANEL_TITLE,
                sidebar_icon=PANEL_ICON,
                require_admin=False,
                config={},
                config_panel_domain=DOMAIN,
                embed_iframe=False,
                handle_safe_area=True,
            )
        except ValueError:
            _LOGGER.debug("Quran panel is already registered")
        domain_data["frontend_registered"] = True
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    data = hass.data.get(DOMAIN, {})
    data.pop(entry.entry_id, None)
    remaining_entries = [
        key for key in data
        if key not in {"frontend_registered", MANAGER_KEY, "state_store", "state_store_helper"}
    ]
    if not remaining_entries:
        manager = data.get(MANAGER_KEY)
        if manager is not None:
            await manager.async_stop_manager()
        if frontend.async_panel_exists(hass, PANEL_URL):
            frontend.async_remove_panel(hass, PANEL_URL)
        hass.data.pop(DOMAIN, None)
    return True
