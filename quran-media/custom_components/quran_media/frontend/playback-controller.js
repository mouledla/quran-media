import {localPlayer} from "./local-player.js?v=0.16.1";
export const LOCAL_PLAYER = "__local_device__";

const ACTIVE_STATES = new Set(["playing", "paused", "buffering"]);
const TERMINAL_STATES = new Set(["idle", "off"]);

export class QueueManager {
  constructor(catalog = null) { this.catalog = catalog; }
  setCatalog(catalog) { this.catalog = catalog; }
  reciter(id){ return this.catalog?.reciters?.find(r => Number(r.id) === Number(id)); }
  moshaf(track){ return this.reciter(track?.reciterId)?.moshaf?.find(m => Number(m.id) === Number(track?.moshafId)); }
  available(track){
    const ids = String(this.moshaf(track)?.surah_list || "").split(",").map(Number).filter(Boolean).sort((a,b)=>a-b);
    if(ids.length) return ids;
    return (this.catalog?.surahs || []).map(s=>Number(s.id)).filter(Boolean).sort((a,b)=>a-b);
  }
  adjacent(track, delta = 1, wrap = false){
    if(!track) return null;
    const ids = this.available(track);
    if(!ids.length) return null;
    const current = Number(track.surahId);
    let index = ids.indexOf(current);
    if(index < 0){
      const candidate = delta > 0 ? ids.find(x=>x>current) : [...ids].reverse().find(x=>x<current);
      return candidate ? {...track, surahId:candidate} : (wrap ? {...track, surahId: delta>0?ids[0]:ids.at(-1)} : null);
    }
    let next = index + delta;
    if(next < 0 || next >= ids.length){
      if(!wrap) return null;
      next = next < 0 ? ids.length - 1 : 0;
    }
    return {...track, surahId:ids[next]};
  }
}

// Backend owns queue decisions. Frontend never advances it automatically.
export class QuranPlaybackController {
  constructor({onChange=()=>{},onError=()=>{},onNotice=()=>{}}={}){
    Object.assign(this,{onChange,onError,onNotice,hass:null,sessions:{},queue:new QueueManager(),ids:[],busy:new Set(),volumeTimers:{},pendingVolume:{},signature:'',lastRead:0,connected:true});
  }
  setCatalog(c){this.queue.setCatalog(c);localPlayer.queue=this.queue;}
  async setHass(h){
    this.hass=h;
    if(!this.connected)return;
    if((!this.idsLoaded||Date.now()-(this.idsAt||0)>30000)&&!this.loadingIds){this.loadingIds=true;try{this.ids=await h.callWS({type:'quran_media/players'});this.idsLoaded=true;this.idsAt=Date.now();}catch(e){this.onError(e.message||String(e));}finally{this.loadingIds=false;}this.onChange();}
    const sig=JSON.stringify(this.players().map(s=>[s.entity_id,s.state,s.attributes.media_content_id,s.attributes.repeat,s.attributes.volume_level,s.attributes.is_volume_muted]));
    if(sig!==this.signature){this.signature=sig;this.onChange();this.refreshSoon();}
  }
  connect(){this.localListener ||= ()=>{if(localPlayer.error){this.onError(localPlayer.error);localPlayer.error=null;}this.onChange();};localPlayer.listeners.add(this.localListener);this.connected=true;this.idsLoaded=false;this.signature="";if(this.hass)this.setHass(this.hass);}
  dispose(){localPlayer.listeners.delete(this.localListener);this.connected=false;clearTimeout(this.refreshTimer);for(const t of Object.keys(this.pendingVolume)){clearTimeout(this.volumeTimers[t]);delete this.pendingVolume[t];delete this.volumeTimers[t];}}
  refreshSoon(){if(!this.connected||this.refreshTimer)return;this.refreshTimer=setTimeout(()=>{this.refreshTimer=null;this.refresh();},150);}
  async refresh(){
    if(!this.hass||!this.connected)return;
    if(this.reading){this.readAgain=true;return;}
    this.reading=true;this.lastRead=Date.now();
    try{const next=await this.hass.callWS({type:'quran_media/sessions_get'});if(this.connected){const signature=JSON.stringify(next||{});if(signature!==JSON.stringify(this.sessions)){this.sessions=next||{};this.onChange();}}}
    catch(e){this.onError(e.message||String(e));}
    finally{this.reading=false;if(this.readAgain){this.readAgain=false;this.refreshSoon();}}
  }
  tick(){if(this.connected&&Date.now()-this.lastRead>8000){this.refreshSoon();}  }
  players(){return this.ids.map(id=>this.hass?.states?.[id]).filter(Boolean).sort((a,b)=>this.targetName(a.entity_id).localeCompare(this.targetName(b.entity_id)));}
  targetState(t){if(t===LOCAL_PLAYER)return {entity_id:t,state:localPlayer.state,attributes:localPlayer.attributes()};return this.ids.includes(t)?this.hass?.states?.[t]:null;}
  targetName(t){if(t===LOCAL_PLAYER)return "Dit apparaat";return this.hass?.states?.[t]?.attributes?.friendly_name||t||'Kies apparaat';}
  isAvailable(t){const s=this.targetState(t);return !!s&&!['unknown','unavailable'].includes(s.state);}
  isBusy(t){return t===LOCAL_PLAYER?localPlayer.busy:this.busy.has(t);}
  snapshot(){const out={};for(const [t,s] of Object.entries(this.sessions)){const st=this.targetState(t),a=st?.attributes||{};if(!st||!ACTIVE_STATES.has(st.state)||a.media_content_id!==s.contentId||a.app_id!==s.appId)continue;let p=Number(a.media_position)||0,d=Number(a.media_duration)||s.duration||0;const stamp=Date.parse(a.media_position_updated_at);if(st.state==='playing'&&Number.isFinite(stamp))p+=Math.max(0,(Date.now()-stamp)/1000);out[t]={...s,actualState:st.state,phase:st.state==='playing'?'active':st.state,position:d?Math.min(p,d):p,duration:d,targetName:this.targetName(t),available:true};}const local=localPlayer.snapshot();if(local)out[LOCAL_PLAYER]=local;return out;}
  activeSessions(){return Object.values(this.snapshot());}
  preferredActive(t){const a=this.activeSessions();return a.find(s=>s.target===t)||a.find(s=>s.actualState==='playing')||a[0];}
  async action(action,target,args={}){
    if(target===LOCAL_PLAYER){localPlayer.queue=this.queue;return localPlayer.action(action,args);}
    if(!this.isAvailable(target)){this.onError('Kies een beschikbare Home Assistant-speler.');return false;}
    if(this.busy.has(target))return false;
    this.busy.add(target);this.onChange();
    try{await this.hass.callWS({type:'quran_media/playback_action',action,target,...args});await this.refresh();return true;}
    catch(e){this.onError(e.message||String(e));return false;}
    finally{this.busy.delete(target);this.onChange();this.refreshSoon();}
  }
  play(t,track,opts={}){return this.action('play',t,{track,autoNext:opts.autoNext!==false,repeatMode:opts.repeatMode||'off'});}
  toggle(t,track,_resume=0,opts={}){return this.snapshot()[t]?this.action('toggle',t):this.play(t,track,opts);}
  stop(t){return this.action('stop',t);}
  next(t,d=1){return this.action(d>0?'next':'previous',t);}
  setRepeat(t,r){return this.action('set_repeat',t,{repeatMode:r});}
  async service(t,name,data={}){if(!this.isAvailable(t))return;try{await this.hass.callService('media_player',name,{entity_id:t,...data});}catch(e){this.onError(e.message||String(e));}}
  setVolume(t,v){if(!Number.isFinite(v))return;if(t===LOCAL_PLAYER){localPlayer.setVolume(v);return;}this.pendingVolume[t]=Math.max(0,Math.min(1,v));clearTimeout(this.volumeTimers[t]);this.volumeTimers[t]=setTimeout(()=>this.flushVolume(t),150);}
  async flushVolume(t,v=this.pendingVolume[t]){if(t===LOCAL_PLAYER){if(Number.isFinite(v))localPlayer.setVolume(v);return;}clearTimeout(this.volumeTimers[t]);delete this.pendingVolume[t];delete this.volumeTimers[t];if(Number.isFinite(v))await this.service(t,'volume_set',{volume_level:Math.max(0,Math.min(1,v))});}
  toggleMute(t){if(t===LOCAL_PLAYER)return localPlayer.toggleMute();return this.service(t,'volume_mute',{is_volume_muted:!this.targetState(t)?.attributes?.is_volume_muted});}
  seek(t,v){if(t===LOCAL_PLAYER)return localPlayer.seek(v);if(this.snapshot()[t]&&Number.isFinite(v))return this.service(t,'media_seek',{seek_position:v});}
}
