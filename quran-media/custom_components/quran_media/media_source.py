"""Expose MP3Quran as a searchable Home Assistant media source."""
from __future__ import annotations

from typing import Any

from homeassistant.components.media_player import (
    BrowseError,
    MediaClass,
    MediaType,
    SearchMedia,
    SearchMediaQuery,
)
from homeassistant.components.media_source import (
    BrowseMediaSource,
    MediaSource,
    MediaSourceItem,
    PlayMedia,
    Unresolvable,
)
from homeassistant.core import HomeAssistant

from .api import QuranApiClient, QuranApiError
from .const import DEFAULT_LANGUAGE, DOMAIN, NAME


async def async_get_media_source(hass: HomeAssistant) -> QuranMediaSource:
    """Set up Quran media source."""
    return QuranMediaSource(hass)


class QuranMediaSource(MediaSource):
    """Provide Quran recitations from MP3Quran."""

    name = NAME

    def __init__(self, hass: HomeAssistant) -> None:
        super().__init__(DOMAIN)
        self.hass = hass

    @property
    def language(self) -> str:
        entries = self.hass.config_entries.async_entries(DOMAIN)
        if entries:
            return entries[0].data.get("language", DEFAULT_LANGUAGE)
        return DEFAULT_LANGUAGE

    @property
    def api(self) -> QuranApiClient:
        return QuranApiClient(self.hass, self.language)

    async def _reciters(self) -> list[dict[str, Any]]:
        try:
            return await self.api.reciters()
        except QuranApiError as err:
            raise BrowseError(str(err)) from err

    async def _surahs(self) -> dict[int, str]:
        try:
            data = await self.api.surahs()
        except QuranApiError as err:
            raise BrowseError(str(err)) from err
        return {int(item["id"]): str(item["name"]).strip() for item in data}

    async def async_browse_media(self, item: MediaSourceItem) -> BrowseMediaSource:
        identifier = (item.identifier or "").strip("/")
        try:
            if not identifier:
                return await self._browse_root()
            parts = identifier.split("/")
            if parts[0] == "reciter" and len(parts) == 2:
                return await self._browse_reciter(int(parts[1]))
            if parts[0] == "moshaf" and len(parts) == 3:
                return await self._browse_moshaf(int(parts[1]), int(parts[2]))
        except (ValueError, KeyError) as err:
            raise BrowseError("Invalid Quran media path") from err
        raise BrowseError("Quran media item not found")

    async def _browse_root(self) -> BrowseMediaSource:
        reciters = sorted(await self._reciters(), key=lambda x: x.get("name", "").casefold())
        children = [
            BrowseMediaSource(
                domain=DOMAIN,
                identifier=f"reciter/{reciter['id']}",
                media_class=MediaClass.ARTIST,
                media_content_type=MediaType.MUSIC,
                title=reciter.get("name", f"Reciter {reciter['id']}"),
                can_play=False,
                can_expand=True,
                can_search=True,
                search_media_classes=[MediaClass.ALBUM, MediaClass.TRACK],
                children_media_class=MediaClass.ALBUM,
            )
            for reciter in reciters
            if reciter.get("moshaf")
        ]
        return BrowseMediaSource(
            domain=DOMAIN,
            identifier=None,
            media_class=MediaClass.APP,
            media_content_type=MediaType.MUSIC,
            title=NAME,
            can_play=False,
            can_expand=True,
            can_search=True,
            search_media_classes=[MediaClass.ARTIST, MediaClass.ALBUM, MediaClass.TRACK],
            children_media_class=MediaClass.ARTIST,
            children=children,
        )

    async def _browse_reciter(self, reciter_id: int) -> BrowseMediaSource:
        reciter = next((r for r in await self._reciters() if int(r["id"]) == reciter_id), None)
        if reciter is None:
            raise BrowseError("Reciter not found")
        children = [
            BrowseMediaSource(
                domain=DOMAIN,
                identifier=f"moshaf/{reciter_id}/{moshaf['id']}",
                media_class=MediaClass.ALBUM,
                media_content_type=MediaType.MUSIC,
                title=moshaf.get("name", f"Reading {moshaf['id']}"),
                can_play=False,
                can_expand=True,
                can_search=True,
                search_media_classes=[MediaClass.TRACK],
                children_media_class=MediaClass.TRACK,
            )
            for moshaf in reciter.get("moshaf", [])
        ]
        return BrowseMediaSource(
            domain=DOMAIN,
            identifier=f"reciter/{reciter_id}",
            media_class=MediaClass.ARTIST,
            media_content_type=MediaType.MUSIC,
            title=reciter.get("name", f"Reciter {reciter_id}"),
            can_play=False,
            can_expand=True,
            can_search=True,
            search_media_classes=[MediaClass.ALBUM, MediaClass.TRACK],
            children_media_class=MediaClass.ALBUM,
            children=children,
        )

    async def _browse_moshaf(self, reciter_id: int, moshaf_id: int) -> BrowseMediaSource:
        reciter = next((r for r in await self._reciters() if int(r["id"]) == reciter_id), None)
        if reciter is None:
            raise BrowseError("Reciter not found")
        moshaf = next((m for m in reciter.get("moshaf", []) if int(m["id"]) == moshaf_id), None)
        if moshaf is None:
            raise BrowseError("Reading not found")
        names = await self._surahs()
        available = [int(x) for x in str(moshaf.get("surah_list", "")).split(",") if x.strip().isdigit()]
        children = [self._track(reciter_id, moshaf_id, surah_id, names.get(surah_id)) for surah_id in available]
        return BrowseMediaSource(
            domain=DOMAIN,
            identifier=f"moshaf/{reciter_id}/{moshaf_id}",
            media_class=MediaClass.ALBUM,
            media_content_type=MediaType.MUSIC,
            title=moshaf.get("name", f"Reading {moshaf_id}"),
            can_play=False,
            can_expand=True,
            can_search=True,
            search_media_classes=[MediaClass.TRACK],
            children_media_class=MediaClass.TRACK,
            children=children,
        )

    def _track(self, reciter_id: int, moshaf_id: int, surah_id: int, name: str | None) -> BrowseMediaSource:
        return BrowseMediaSource(
            domain=DOMAIN,
            identifier=f"track/{reciter_id}/{moshaf_id}/{surah_id}",
            media_class=MediaClass.TRACK,
            media_content_type="audio/mpeg",
            title=f"{surah_id:03d} - {name or f'Surah {surah_id}'}",
            can_play=True,
            can_expand=False,
        )

    async def async_search_media(self, item: MediaSourceItem, query: SearchMediaQuery) -> SearchMedia:
        """Search reciters, readings and surahs from Home Assistant's media browser."""
        needle = query.search_query.strip().casefold()
        if not needle:
            return SearchMedia(result=[])
        reciters = await self._reciters()
        names = await self._surahs()
        identifier = (item.identifier or "").strip("/")
        results: list[BrowseMediaSource] = []

        def allowed(media_class: MediaClass) -> bool:
            return not query.media_filter_classes or media_class in query.media_filter_classes

        reciter_scope: int | None = None
        moshaf_scope: int | None = None
        parts = identifier.split("/") if identifier else []
        if parts and parts[0] in {"reciter", "moshaf"}:
            try:
                reciter_scope = int(parts[1])
                if parts[0] == "moshaf" and len(parts) > 2:
                    moshaf_scope = int(parts[2])
            except ValueError:
                pass

        for reciter in reciters:
            rid = int(reciter["id"])
            if reciter_scope is not None and rid != reciter_scope:
                continue
            rname = str(reciter.get("name", ""))
            if reciter_scope is None and allowed(MediaClass.ARTIST) and needle in rname.casefold():
                results.append(BrowseMediaSource(
                    domain=DOMAIN, identifier=f"reciter/{rid}", media_class=MediaClass.ARTIST,
                    media_content_type=MediaType.MUSIC, title=rname, can_play=False, can_expand=True,
                ))
            for moshaf in reciter.get("moshaf", []):
                mid = int(moshaf["id"])
                if moshaf_scope is not None and mid != moshaf_scope:
                    continue
                mname = str(moshaf.get("name", ""))
                if allowed(MediaClass.ALBUM) and needle in mname.casefold():
                    results.append(BrowseMediaSource(
                        domain=DOMAIN, identifier=f"moshaf/{rid}/{mid}", media_class=MediaClass.ALBUM,
                        media_content_type=MediaType.MUSIC, title=f"{rname} · {mname}", can_play=False, can_expand=True,
                    ))
                if allowed(MediaClass.TRACK):
                    available = {int(x) for x in str(moshaf.get("surah_list", "")).split(",") if x.strip().isdigit()}
                    for sid, sname in names.items():
                        if sid not in available:
                            continue
                        if needle in sname.casefold() or needle == str(sid) or needle in f"{sid:03d}":
                            results.append(BrowseMediaSource(
                                domain=DOMAIN,
                                identifier=f"track/{rid}/{mid}/{sid}",
                                media_class=MediaClass.TRACK,
                                media_content_type="audio/mpeg",
                                title=f"{sname} · {rname}",
                                can_play=True,
                                can_expand=False,
                            ))
                            if len(results) >= 100:
                                return SearchMedia(result=results)
        return SearchMedia(result=results[:100])

    async def async_resolve_media(self, item: MediaSourceItem) -> PlayMedia:
        identifier = (item.identifier or "").strip("/")
        parts = identifier.split("/")
        if len(parts) != 4 or parts[0] != "track":
            raise Unresolvable("This Quran item is not playable")
        try:
            reciter_id, moshaf_id, surah_id = map(int, parts[1:])
        except ValueError as err:
            raise Unresolvable("Invalid Quran track") from err
        try:
            reciters = await self.api.reciters()
        except QuranApiError as err:
            raise Unresolvable(str(err)) from err
        reciter = next((r for r in reciters if int(r["id"]) == reciter_id), None)
        if reciter is None:
            raise Unresolvable("Reciter not found")
        moshaf = next((m for m in reciter.get("moshaf", []) if int(m["id"]) == moshaf_id), None)
        if moshaf is None:
            raise Unresolvable("Reading not found")
        available = {int(x) for x in str(moshaf.get("surah_list", "")).split(",") if x.strip().isdigit()}
        if surah_id not in available:
            raise Unresolvable("Surah not available for this reciter")
        server = str(moshaf.get("server", "")).rstrip("/")
        if not server.startswith(("https://", "http://")):
            raise Unresolvable("Invalid audio server URL")
        return PlayMedia(f"{server}/{surah_id:03d}.mp3", "audio/mpeg")
