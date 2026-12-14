"""MP3Quran API client used by Quran Media."""
from __future__ import annotations

import asyncio
import time
from typing import Any

from aiohttp import ClientError

from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import API_BASE, CACHE_SECONDS

_CACHE: dict[str, tuple[float, Any]] = {}
_CACHE_LOCK = asyncio.Lock()


class QuranApiError(Exception):
    """Raised when the MP3Quran API cannot be reached or parsed."""


class QuranApiClient:
    """Small cached client for the public MP3Quran API."""

    def __init__(self, hass: HomeAssistant, language: str) -> None:
        self.hass = hass
        self.language = language

    async def _get_json(self, path: str) -> Any:
        url = f"{API_BASE}/{path}"
        now = time.monotonic()
        cached = _CACHE.get(url)
        if cached and now - cached[0] < CACHE_SECONDS:
            return cached[1]
        async with _CACHE_LOCK:
            cached = _CACHE.get(url)
            if cached and time.monotonic() - cached[0] < CACHE_SECONDS:
                return cached[1]
            session = async_get_clientsession(self.hass)
            try:
                async with session.get(url, timeout=20) as response:
                    response.raise_for_status()
                    data = await response.json(content_type=None)
            except (ClientError, asyncio.TimeoutError, ValueError) as err:
                raise QuranApiError(f"MP3Quran API request failed: {err}") from err
            _CACHE[url] = (time.monotonic(), data)
            return data

    async def reciters(self) -> list[dict[str, Any]]:
        data = await self._get_json(f"reciters?language={self.language}")
        return data.get("reciters", [])

    async def surahs_for(self, language: str) -> list[dict[str, Any]]:
        data = await self._get_json(f"suwar?language={language}")
        return data.get("suwar", [])

    async def surahs(self) -> list[dict[str, Any]]:
        return await self.surahs_for(self.language)

    async def catalog(self) -> dict[str, Any]:
        # English + Arabic names make search useful regardless of configured UI language.
        reciters, surahs, surahs_en, surahs_ar = await asyncio.gather(
            self.reciters(), self.surahs(), self.surahs_for("eng"), self.surahs_for("ar")
        )
        return {
            "reciters": reciters,
            "surahs": surahs,
            "surahs_en": surahs_en,
            "surahs_ar": surahs_ar,
            "language": self.language,
        }
