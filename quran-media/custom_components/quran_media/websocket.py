"""WebSocket API for the Quran Media panel."""
from __future__ import annotations

from copy import deepcopy

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback, Context
from homeassistant.auth.permissions.const import POLICY_READ, POLICY_CONTROL

from .api import QuranApiClient, QuranApiError
from .const import DEFAULT_LANGUAGE, DOMAIN
from .playback_manager import MANAGER_KEY
from .storage import async_load_store as _load_store, async_save_store as _save_store



def _language(hass: HomeAssistant) -> str:
    entries = hass.config_entries.async_entries(DOMAIN)
    return entries[0].data.get("language", DEFAULT_LANGUAGE) if entries else DEFAULT_LANGUAGE

def _defaults() -> dict:
    return {
        "favReciters": [],
        "favTracks": [],
        "recent": [],
        "progress": {},
        "lastTrack": None,
        "lastTarget": None,
        "updatedAt": 0,
    }


def _user_id(connection: websocket_api.ActiveConnection) -> str:
    return str(getattr(connection.user, "id", None) or "default")


def _clean_track(value: object) -> dict | None:
    if not isinstance(value, dict):
        return None
    try:
        return {
            "reciterId": int(value["reciterId"]),
            "moshafId": int(value["moshafId"]),
            "surahId": int(value["surahId"]),
        }
    except (KeyError, TypeError, ValueError):
        return None


@callback
def async_setup(hass: HomeAssistant) -> None:
    websocket_api.async_register_command(hass, ws_catalog)
    websocket_api.async_register_command(hass, ws_sync_get)
    websocket_api.async_register_command(hass, ws_sync_set)
    websocket_api.async_register_command(hass, ws_sessions_get)
    websocket_api.async_register_command(hass, ws_players)
    websocket_api.async_register_command(hass, ws_playback_action)


@websocket_api.websocket_command({vol.Required("type"): "quran_media/catalog"})
@websocket_api.async_response
async def ws_catalog(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    """Return the Quran catalog used by the panel."""
    try:
        data = await QuranApiClient(hass, _language(hass)).catalog()
    except QuranApiError as err:
        connection.send_error(msg["id"], "api_error", str(err))
        return
    connection.send_result(msg["id"], data)


@websocket_api.websocket_command({vol.Required("type"): "quran_media/sync_get"})
@websocket_api.async_response
async def ws_sync_get(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    data = await _load_store(hass)
    prefs = deepcopy(data["users"].get(_user_id(connection), _defaults()))
    connection.send_result(msg["id"], prefs)


@websocket_api.websocket_command({vol.Required("type"): "quran_media/sync_set", vol.Required("data"): dict})
@websocket_api.async_response
async def ws_sync_set(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    incoming = msg["data"]
    allowed = {"favReciters", "favTracks", "recent", "progress", "lastTrack", "lastTarget", "updatedAt"}
    cleaned = _defaults()
    for key in allowed:
        if key in incoming:
            cleaned[key] = deepcopy(incoming[key])
    cleaned["favReciters"] = list(cleaned.get("favReciters") or [])[:250]
    cleaned["favTracks"] = list(cleaned.get("favTracks") or [])[:250]
    cleaned["recent"] = list(cleaned.get("recent") or [])[:50]
    cleaned["lastTrack"] = _clean_track(cleaned.get("lastTrack"))
    if cleaned.get("lastTarget") is not None:
        cleaned["lastTarget"] = str(cleaned["lastTarget"])[:255]
    progress = cleaned.get("progress") if isinstance(cleaned.get("progress"), dict) else {}
    if len(progress) > 500:
        progress = dict(sorted(progress.items(), key=lambda item: item[1].get("updatedAt", 0) if isinstance(item[1], dict) else 0, reverse=True)[:500])
    cleaned["progress"] = progress
    data = await _load_store(hass)
    data["users"][_user_id(connection)] = cleaned
    await _save_store(hass, data)
    connection.send_result(msg["id"], {"ok": True})


def _allowed(connection, target, policy):
    return connection.user.permissions.check_entity(target, policy)


@websocket_api.websocket_command({vol.Required("type"): "quran_media/players"})
@websocket_api.async_response
async def ws_players(hass, connection, msg):
    manager = hass.data.get(DOMAIN, {}).get(MANAGER_KEY)
    connection.send_result(msg["id"], [t for t in manager.players() if _allowed(connection,t,POLICY_CONTROL)] if manager else [])


@websocket_api.websocket_command({vol.Required("type"): "quran_media/sessions_get"})
@websocket_api.async_response
async def ws_sessions_get(hass, connection, msg):
    manager = hass.data.get(DOMAIN, {}).get(MANAGER_KEY)
    try:
        targets = [t for t in manager.players() if _allowed(connection,t,POLICY_READ)] if manager else []
        sessions = await manager.snapshot(targets, Context(user_id=connection.user.id)) if manager else {}
        connection.send_result(msg["id"], sessions)
    except Exception as err:
        connection.send_error(msg["id"], "queue_error", str(err))


_PLAYBACK_SCHEMA = {
    vol.Required("type"): "quran_media/playback_action",
    vol.Required("action"): vol.In({"play", "toggle", "stop", "next", "previous", "set_repeat", "set_auto_next"}),
    vol.Required("target"): str,
    vol.Optional("track"): dict,
    vol.Optional("repeatMode"): str,
    vol.Optional("autoNext"): bool,
}


@websocket_api.websocket_command(_PLAYBACK_SCHEMA)
@websocket_api.async_response
async def ws_playback_action(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    """Execute one serialized backend playback command."""
    manager = hass.data.get(DOMAIN, {}).get(MANAGER_KEY)
    if manager is None:
        connection.send_error(msg["id"], "not_ready", "Quran playback manager is not ready")
        return
    kwargs = {
        key: deepcopy(msg[key])
        for key in ("track", "repeatMode", "autoNext")
        if key in msg
    }
    try:
        if not _allowed(connection, msg["target"], POLICY_CONTROL):
            connection.send_error(msg["id"], "unauthorized", "Geen toegang tot deze speler")
            return
        snapshot = await manager.async_action(msg["action"], msg["target"], context=Context(user_id=connection.user.id), **kwargs)
    except ValueError as err:
        connection.send_error(msg["id"], "invalid_action", str(err))
        return
    except Exception as err:  # noqa: BLE001
        connection.send_error(msg["id"], "playback_error", str(err))
        return
    connection.send_result(msg["id"], {"ok": True, "sessions": snapshot})
