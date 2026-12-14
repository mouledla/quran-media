"""Standalone queue coordinator. HA owns audio transport; no stop/retry timers."""
from __future__ import annotations
import asyncio
import logging
from datetime import datetime, timezone
from urllib.parse import urlsplit
from homeassistant.core import callback
from .api import QuranApiClient
from .const import DOMAIN, DEFAULT_LANGUAGE

MANAGER_KEY = 'playback_manager'
LOCAL_PLAYER = '__local_device__'
ACTIVE = {'playing', 'paused', 'buffering'}
_LOGGER = logging.getLogger(__name__)

def url_key(value):
    """Match complete URL, never a basename or a title."""
    if not isinstance(value, str):
        return None
    try:
        p = urlsplit(value)
        if p.scheme not in ('http', 'https') or not p.hostname:
            return None
        return (p.scheme, p.netloc.lower(), p.path, p.query)
    except ValueError:
        return None


def catalog_index(catalog):
    index = {}
    queues = {}
    for r in catalog.get('reciters', []):
        for m in r.get('moshaf', []):
            try:
                rid, mid = int(r['id']), int(m['id'])
                server = m['server'].rstrip('/')
                ids = sorted({int(x) for x in m['surah_list'].split(',') if x.strip().isdigit() and 1 <= int(x) <= 114})
            except (KeyError, TypeError, ValueError, AttributeError):
                continue
            urls = {}
            for sid in ids:
                url = f'{server}/{sid:03d}.mp3'
                key = url_key(url)
                if key:
                    urls[sid] = url
                    index.setdefault(key, {'reciterId': rid, 'moshafId': mid, 'surahId': sid})
            queues[rid, mid] = urls
    return index, queues


def queue_urls(queues, track, auto_next):
    rid, mid, sid = (int(track[k]) for k in ('reciterId','moshafId','surahId'))
    urls = queues.get((rid,mid), {})
    if sid not in urls:
        raise ValueError('Deze surah is niet beschikbaar bij deze reciter.')
    return [url for i,url in urls.items() if i >= sid] if auto_next else [urls[sid]]



def natural_end(old, new, expected):
    """Only a matching track with reliable duration and near-end evidence."""
    if not old or not new or old.state != 'playing' or new.state != 'idle':
        return False
    if url_key(old.attributes.get('media_content_id')) != expected:
        return False
    a, b = old.attributes, new.attributes
    if b.get('media_content_id') and url_key(b['media_content_id']) != expected:
        return False
    if str(b.get('media_idle_reason', b.get('idle_reason', ''))).upper() in {'CANCELLED','CANCELED','INTERRUPTED','ERROR'}:
        return False
    try:
        duration = float(a.get('media_duration') or 0)
        position = float(a['media_position'])
        if duration <= 0 or position < 0: return False
        stamp = a.get('media_position_updated_at')
        if isinstance(stamp, str): stamp = datetime.fromisoformat(stamp.replace('Z','+00:00'))
        if stamp is not None:
            position += max(0, (new.last_updated - stamp).total_seconds())
        if url_key(b.get('media_content_id')) == expected and b.get('media_position') is not None:
            position = max(position, float(b['media_position']))
        return duration - 1 <= position <= duration + 5
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
        return False

class QuranPlaybackManager:
    def __init__(self, hass):
        self.hass = hass
        self._locks = {}
        self._catalog = None
        self._index = {}
        self._queues = {}
        self._catalog_lock = asyncio.Lock()
        self._sessions = {}
        self._unsubs = []
        self._running = False

    async def async_start(self):
        self._running = True
        self._unsubs = [self.hass.bus.async_listen('state_changed', self._on_state),
                        self.hass.bus.async_listen('call_service', self._on_service)]

    async def async_stop_manager(self):
        self._running = False
        for unsub in self._unsubs: unsub()
        self._unsubs.clear()
        self._sessions.clear()

    @callback
    def _on_state(self, event):
        t = event.data.get('entity_id')
        if self._running and t in self._sessions:
            self.hass.async_create_task(self._changed(t, event.data.get('old_state'), event.data.get('new_state'), self._sessions[t]))

    @callback
    def _on_service(self, event):
        # External stop/off must cancel automatic continuation before the idle event.
        if event.data.get('domain') != 'media_player' or event.data.get('service') not in ('media_stop','turn_off','media_play_media','play_media'):
            return
        if event.context.id in getattr(self, '_own_contexts', set()): return
        data = event.data.get('service_data') or {}
        targets = data.get('entity_id') or []
        if isinstance(targets, str): targets = [targets]
        # For group/area/device or all targets, conservatively disable auto queue.
        if not targets or 'all' in targets: targets = list(self._sessions)
        for t in targets: self._sessions.pop(t, None)

    def players(self):
        return sorted(s.entity_id for s in self.hass.states.async_all('media_player')
                      if int(s.attributes.get('supported_features') or 0) & 512)

    async def _ensure_catalog(self):
        async with self._catalog_lock:
            if self._catalog is None:
                entries = self.hass.config_entries.async_entries(DOMAIN)
                language = entries[0].data.get('language', DEFAULT_LANGUAGE) if entries else DEFAULT_LANGUAGE
                self._catalog = await QuranApiClient(self.hass, language).catalog()
                self._index, self._queues = catalog_index(self._catalog)

    def _track(self, state):
        if not state or state.state not in ACTIVE: return None
        a = state.attributes
        if 'spotify' in str(a.get('app_name','')).lower(): return None
        return self._index.get(url_key(a.get('media_content_id')))

    def _session(self, target):
        st = self.hass.states.get(target)
        track = self._track(st)
        if not track: return None
        a = st.attributes
        own = self._sessions.get(target) or {}
        if own.get('url') != url_key(a.get('media_content_id')): own = {}
        return {'target':target,'track':track,'actualState':st.state,
                'phase':'active' if st.state=='playing' else st.state,
                'repeatMode':own.get('repeatMode','off'),'autoNext':own.get('autoNext',False),
                'targetName':a.get('friendly_name',target),'contentId':a.get('media_content_id'),
                'appId':a.get('app_id'),'duration':a.get('media_duration') or 0,'updatedAt':0}

    async def snapshot(self, targets=None, context=None):
        targets = self.players() if targets is None else targets
        if not targets: return {}
        await self._ensure_catalog()
        return {t:s for t in targets if (s:=self._session(t))}

    def _adjacent(self, track, delta, wrap=False):
        r,m,i = (int(track[k]) for k in ('reciterId','moshafId','surahId'))
        ids = sorted(self._queues.get((r,m), {}))
        if i not in ids: return None
        j = ids.index(i)+delta
        if not 0 <= j < len(ids):
            if not wrap: return None
            j %= len(ids)
        return {**track,'surahId':ids[j]}

    async def _call(self, target, service, context=None, **data):
        from homeassistant.core import Context
        # A distinct context for our calls prevents external-service detection
        # from cancelling our own queue. Retain the initiating user's identity.
        ctx = Context(user_id=getattr(context,'user_id',None), parent_id=getattr(context,'id',None))
        if not hasattr(self,'_own_contexts'): self._own_contexts=set()
        self._own_contexts.add(ctx.id)
        try:
            await self.hass.services.async_call('media_player',service,{'entity_id':target,**data},blocking=True,context=ctx)
        finally:
            # Bus callback runs asynchronously; retain a bounded set of recent IDs.
            if len(self._own_contexts)>512: self._own_contexts.pop()

    async def _play(self, target, track, repeat, auto, context):
        urls = queue_urls(self._queues,track,False)
        session = {'track':dict(track),'url':url_key(urls[0]),'repeatMode':repeat,
                   'autoNext':bool(auto),'context':context,'confirmed':False,'started':datetime.now(timezone.utc)}
        self._sessions[target]=session
        try:
            await self._call(target,'play_media',context,media_content_id=urls[0],media_content_type='music')
        except Exception:
            if self._sessions.get(target) is session: self._sessions.pop(target,None)
            raise
        _LOGGER.debug('Quran play requested on %s: %s',target,urls[0])

    async def _changed(self,target,old,new,session):
        async with self._locks.setdefault(target,asyncio.Lock()):
            if not self._running or self._sessions.get(target) is not session or not new: return
            if self.hass.states.get(target) != new: return
            if session.get('started') and new.last_updated < session['started']: return
            match = url_key(new.attributes.get('media_content_id')) == session['url']
            if new.state in ACTIVE:
                if match and new.state=='playing': session['confirmed']=True
                elif session['confirmed'] and not match and new.attributes.get('media_content_id'):
                    self._sessions.pop(target,None)
                return
            if new.state not in ('idle','off'): return
            if not session['confirmed']: return
            # No retry or restart on an early/unknown end. Never send media_stop here.
            self._sessions.pop(target,None)
            if not natural_end(old,new,session['url']):
                _LOGGER.debug('Quran queue ended without reliable natural-end evidence on %s',target)
                return
            track = session['track'] if session['repeatMode']=='one' else self._adjacent(session['track'],1,session['repeatMode']=='all') if session['autoNext'] or session['repeatMode']=='all' else None
            if track is None: return
            # Recheck current entity immediately before a single next-track call.
            if self.hass.states.get(target) != new: return
            try:
                await self._play(target,track,session['repeatMode'],session['autoNext'],session['context'])
            except Exception:
                _LOGGER.exception('Quran queue continuation failed on %s',target)

    async def async_action(self, action, target, context=None, **kw):
        if target not in self.players(): raise ValueError('Kies een Home Assistant-mediaspeler die audio kan afspelen.')
        st = self.hass.states.get(target)
        if st.state in ('unknown','unavailable'): raise ValueError('Dit apparaat is niet beschikbaar.')
        async with self._locks.setdefault(target, asyncio.Lock()):
            await self._ensure_catalog()
            if action=='play':
                repeat=kw.get('repeatMode','off')
                if repeat not in ('off','one','all'): raise ValueError('Ongeldige herhaalmodus.')
                await self._play(target,kw['track'],repeat,kw.get('autoNext',True),context)
            else:
                current=self._session(target)
                if not current: raise ValueError('Op dit apparaat is geen bevestigde Quran-sessie actief.')
                if action=='toggle': await self._call(target,'media_pause' if current['actualState'] in ('playing','buffering') else 'media_play',context)
                elif action=='stop':
                    self._sessions.pop(target,None)
                    await self._call(target,'media_stop',context)
                elif action in ('next','previous'):
                    track=self._adjacent(current['track'],1 if action=='next' else -1)
                    if not track: raise ValueError('Geen andere surah beschikbaar in deze richting.')
                    await self._play(target,track,current['repeatMode'],current['autoNext'],context)
                elif action=='set_auto_next':
                    enabled=bool(kw.get('autoNext'))
                    self._sessions[target]={'track':current['track'],'url':url_key(current['contentId']),'repeatMode':('off' if not enabled and current['repeatMode']=='all' else current['repeatMode']),'autoNext':enabled,'context':context,'confirmed':current['actualState']=='playing'}
                elif action=='set_repeat':
                    repeat=kw.get('repeatMode','off')
                    if repeat not in ('off','one','all'): raise ValueError('Ongeldige herhaalmodus.')
                    self._sessions[target]={'track':current['track'],'url':url_key(current['contentId']),'repeatMode':repeat,'autoNext':current['autoNext'] or repeat=='all','context':context,'confirmed':current['actualState']=='playing'}
                else: raise ValueError('Onbekende actie.')
        return {}
